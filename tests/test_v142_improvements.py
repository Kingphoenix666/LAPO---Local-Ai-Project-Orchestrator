"""Regression tests for LAPO v1.4.2 improvements."""
from __future__ import annotations
import json
import tempfile
import unittest
from pathlib import Path
from lapo.config import RuntimeConfig
from lapo.core.orchestrator_guards import sanitize_assistant_message_with_metrics
from lapo.events import EventBus
from lapo.tools.skill_manager import SkillManager
from lapo.tools.workspace_tools import WorkspaceTools
class _FakeLockManager:
    def check_write_permission(self, rel_posix: str, is_existing: bool, is_placeholder: bool):
        return True, ""
    def check_delete_permission(self, rel_posix: str):
        return True, ""
    def mark_modified(self, rel_posix: str) -> None:
        pass
    def record_read(self, rel_posix: str) -> None:
        pass
    def list_locks_dicts(self):
        return []
class _FakeVerificationManager:
    def compute_worktree_fingerprint(self) -> str:
        return "fp_v142"
class TestV142Improvements(unittest.TestCase):
    def test_write_compaction_threshold_config_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = RuntimeConfig(workspace_dir=Path(tmp))
            self.assertEqual(cfg.write_compaction_min_chars, 4000)
            self.assertEqual(cfg.compaction_threshold_pct, 0.75)
            cfg_custom = RuntimeConfig.from_dict(
                {**cfg.to_safe_dict(), "write_compaction_min_chars": 3500}
            )
            self.assertEqual(cfg_custom.write_compaction_min_chars, 3500)
            self.assertEqual(cfg_custom.compaction_threshold_pct, 0.75)
            with self.assertRaises(ValueError):
                RuntimeConfig(workspace_dir=Path(tmp), write_compaction_min_chars=-1)
    def test_write_file_and_inline_compaction_size_bands(self) -> None:
        small_body = "a = 1\n" * 100   # 600 chars (< 1200)
        mid_body = "b = 2\n" * 450     # 2700 chars (1200..3500)
        large_body = "c = 3\n" * 750   # 4500 chars (> 4000)
        for label, body, expect_compacted in (
            ("small", small_body, False),
            ("mid", mid_body, False),
            ("large", large_body, True),
        ):
            raw_native = {
                "role": "assistant",
                "tool_calls": [
                    {
                        "id": f"c_{label}",
                        "function": {
                            "name": "write_file",
                            "arguments": json.dumps({"path": f"{label}.py", "content": body}),
                        },
                    }
                ],
            }
            msg, saved = sanitize_assistant_message_with_metrics(raw_native)
            content_out = json.loads(msg["tool_calls"][0]["function"]["arguments"])["content"]
            if expect_compacted:
                self.assertGreater(saved, 0, msg=label)
                self.assertIn("WRITE STATUS: PENDING", content_out)
            else:
                self.assertEqual(saved, 0, msg=label)
                self.assertEqual(content_out, body)
            raw_inline = {
                "role": "assistant",
                "content": f'<file path="{label}.py">{body}</file>',
            }
            imsg, isaved = sanitize_assistant_message_with_metrics(
                raw_inline, inline_written=[f"{label}.py"]
            )
            if expect_compacted:
                self.assertGreater(isaved, 0, msg=label)
                self.assertIn("WRITE STATUS: SUCCESS", imsg["content"])
            else:
                self.assertEqual(isaved, 0, msg=label)
                self.assertIn(body, imsg["content"])
        raw_mid = {
            "role": "assistant",
            "tool_calls": [
                {
                    "id": "c_custom",
                    "function": {
                        "name": "write_file",
                        "arguments": json.dumps({"path": "mid.py", "content": mid_body}),
                    },
                }
            ],
        }
        msg_custom, saved_custom = sanitize_assistant_message_with_metrics(
            raw_mid, write_compaction_min_chars=1200
        )
        self.assertGreater(saved_custom, 0)
        self.assertIn("WRITE STATUS: PENDING", msg_custom["tool_calls"][0]["function"]["arguments"])
    def test_file_edit_tools_structured_path_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = RuntimeConfig(workspace_dir=Path(tmp))
            wt = WorkspaceTools(cfg, _FakeLockManager(), _FakeVerificationManager(), EventBus())
            bad_cases = [
                ({}, "missing_required_parameter"),
                ({"path": None}, "missing_required_parameter"),
                ({"path": ""}, "invalid_parameter_value"),
                ({"path": "   "}, "invalid_parameter_value"),
                ({"path": 123}, "invalid_parameter_type"),
                ({"path": ["a.py"]}, "invalid_parameter_type"),
            ]
            tools_to_test = [
                "multi_patch_file",
                "patch_file",
                "write_file",
                "append_file",
                "delete_file",
                "restore_backup",
            ]
            for tool_name in tools_to_test:
                for base_args, expected_err in bad_cases:
                    args = dict(base_args)
                    if tool_name == "write_file":
                        args["content"] = "hello"
                    elif tool_name == "multi_patch_file":
                        args["patches"] = [{"target_snippet": "a", "replacement_snippet": "b"}]
                    elif tool_name == "patch_file":
                        args["target_snippet"] = "a"
                        args["replacement_snippet"] = "b"
                    res = json.loads(wt.execute(tool_name, args))
                    self.assertFalse(res.get("success", True), msg=f"{tool_name} {base_args}")
                    self.assertEqual(res.get("error"), expected_err, msg=f"{tool_name} {base_args}")
                    self.assertEqual(res.get("parameter"), "path", msg=f"{tool_name} {base_args}")
                    self.assertIn("message", res)
    def test_skill_manager_read_paths_unique_ambiguous_and_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skills = root / "skills"
            (skills / "NADCO_Audit_Skills").mkdir(parents=True)
            (skills / "Other_Skills").mkdir(parents=True)
            (skills / "INDEX.md").write_text("# Root Index\n", encoding="utf-8")
            (skills / "NADCO_Audit_Skills" / "README.md").write_text("# NADCO README\n", encoding="utf-8")
            (skills / "NADCO_Audit_Skills" / "01_unique.md").write_text("# Unique Guide\n", encoding="utf-8")
            (skills / "Other_Skills" / "README.md").write_text("# Other README\n", encoding="utf-8")
            (root / "secret.txt").write_text("TOP_SECRET", encoding="utf-8")
            cfg = RuntimeConfig(workspace_dir=root / "ws", skills_dir=skills)
            sm = SkillManager(cfg, lambda: skills)
            root_list = json.loads(sm.list_skills({"path": "."}))
            self.assertIn("INDEX.md", root_list["read_paths"])
            self.assertIn("NADCO_Audit_Skills/", root_list["entries"])
            sub_list = json.loads(sm.list_skills({"path": "NADCO_Audit_Skills"}))
            self.assertEqual(
                sub_list["read_paths"],
                ["NADCO_Audit_Skills/01_unique.md", "NADCO_Audit_Skills/README.md"],
            )
            self.assertIn("NADCO README", sm.read_skill({"path": sub_list["read_paths"][1]}))
            self.assertIn("Unique Guide", sm.read_skill({"path": "01_unique.md"}))
            ambig = json.loads(sm.read_skill({"path": "README.md"}))
            self.assertIn("candidates", ambig)
            self.assertEqual(
                ambig["candidates"],
                ["NADCO_Audit_Skills/README.md", "Other_Skills/README.md"],
            )
            bad_read = json.loads(sm.read_skill({}))
            self.assertFalse(bad_read["success"])
            self.assertEqual(bad_read["error"], "missing_required_parameter")
            self.assertEqual(bad_read["parameter"], "path")
            bad_list = json.loads(sm.list_skills({"path": 42}))
            self.assertFalse(bad_list["success"])
            self.assertEqual(bad_list["error"], "invalid_parameter_type")
            with self.assertRaises(PermissionError):
                sm.read_skill({"path": "../secret.txt"})
            with self.assertRaises(PermissionError):
                sm.read_skill({"path": "NADCO_Audit_Skills/../../secret.txt"})
if __name__ == "__main__":
    unittest.main()
