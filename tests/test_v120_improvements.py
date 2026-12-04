"""Tests for LAPO v1.2.0 field-tested fixes and guards."""
from __future__ import annotations
import json
import os
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from lapo.cli import _load_config_from_args, build_parser
from lapo.config import RuntimeConfig
from lapo.core.file_lock_manager import FileLockManager
from lapo.core.orchestrator import ProjectOrchestrator
from lapo.core.verification_manager import VerificationManager, _wrap_powershell_utf8
from lapo.tools.workspace_tools import WorkspaceTools
class TestV120Improvements(unittest.TestCase):
    def _make_tools(self, ws: Path, **cfg_kwargs):
        cfg = RuntimeConfig(workspace_dir=ws, **cfg_kwargs)
        cfg.ensure_orchestrator_dirs()
        lm = FileLockManager(cfg)
        vm = VerificationManager(cfg)
        tools = WorkspaceTools(cfg, lm, vm)
        return cfg, lm, vm, tools
    def test_1_search_text_single_file(self) -> None:
        with TemporaryDirectory() as td:
            ws = Path(td)
            _, _, _, tools = self._make_tools(ws)
            target = ws / "docs" / "guide.md"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("alpha\nneedle_token_123\nomega\n", encoding="utf-8")
            res = json.loads(tools.execute("search_text", {"query": "needle_token_123", "path": "docs/guide.md"}))
            self.assertEqual(res["truncated"], False)
            self.assertEqual(len(res["matches"]), 1)
            self.assertIn("docs/guide.md:2:", res["matches"][0])
    def test_2_compaction_stub_explicit_and_blocked(self) -> None:
        with TemporaryDirectory() as td:
            ws = Path(td)
            _, _, _, tools = self._make_tools(ws)
            big_body = "x = 1\n" * 750
            raw_msg = {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "c1",
                        "type": "function",
                        "function": {
                            "name": "write_file",
                            "arguments": json.dumps({"path": "app.py", "content": big_body}),
                        },
                    }
                ],
            }
            sanitized, saved = ProjectOrchestrator._sanitize_assistant_message_with_metrics(raw_msg)
            self.assertGreater(saved, 500)
            stub_args = json.loads(sanitized["tool_calls"][0]["function"]["arguments"])
            stub_text = stub_args["content"]
            self.assertIn("ORCHESTRATOR COMPACTED", stub_text)
            self.assertIn("WRITE STATUS: PENDING", stub_text)
            self.assertIn("NEVER copy, echo, or imitate", stub_text)
            # Attempting to echo the stub back into write_file MUST be blocked
            blocked = json.loads(tools.execute("write_file", {"path": "app.py", "content": stub_text}))
            self.assertIn("COMPACTION_STUB_BLOCKED", blocked.get("error", ""))
    def test_3_max_same_file_edits_wired_and_cli(self) -> None:
        with TemporaryDirectory() as td:
            ws = Path(td)
            parser = build_parser()
            args = parser.parse_args(["run", "--workspace", str(ws), "--max-same-file-edits", "2"])
            cfg, _ = _load_config_from_args(args)
            self.assertEqual(cfg.max_same_file_edits, 2)
            orch = ProjectOrchestrator(cfg)
            streak: dict[str, int] = {}
            self.assertIsNone(orch._record_edit_and_check_thrashing(streak, ["src/a.py"]))
            w2 = orch._record_edit_and_check_thrashing(streak, ["src/a.py"])
            self.assertIsNotNone(w2)
            self.assertIn("ANTI-THRASHING GUARD", w2 or "")
            # Disabled with 0
            cfg_off = RuntimeConfig(workspace_dir=ws, max_same_file_edits=0)
            orch_off = ProjectOrchestrator(cfg_off)
            streak_off: dict[str, int] = {}
            for _ in range(8):
                self.assertIsNone(orch_off._record_edit_and_check_thrashing(streak_off, ["src/a.py"]))
    def test_4_read_probe_stall_guard(self) -> None:
        with TemporaryDirectory() as td:
            ws = Path(td)
            cfg = RuntimeConfig(workspace_dir=ws, max_read_probe_streak=4)
            orch = ProjectOrchestrator(cfg)
            streak = 0
            idle = False
            nudge = None
            for _ in range(3):
                streak, idle, nudge = orch._update_read_probe_stall(
                    read_probe_streak=streak,
                    checks_passed_idle=idle,
                    substantive_edit=False,
                    ran_checks=False,
                    checks_passed=False,
                    tool_names=["read_file"],
                )
                self.assertIsNone(nudge)
            streak, idle, nudge = orch._update_read_probe_stall(
                read_probe_streak=streak,
                checks_passed_idle=idle,
                substantive_edit=False,
                ran_checks=False,
                checks_passed=False,
                tool_names=["search_text"],
            )
            self.assertIsNotNone(nudge)
            self.assertIn("READ/PROBE STALL GUARD", nudge or "")
            # Post-verification tighter limit (3 turns after green run_checks)
            streak, idle, nudge = orch._update_read_probe_stall(
                read_probe_streak=streak,
                checks_passed_idle=idle,
                substantive_edit=False,
                ran_checks=True,
                checks_passed=True,
                tool_names=["run_checks"],
            )
            self.assertEqual(streak, 0)
            self.assertTrue(idle)
            for i in range(3):
                streak, idle, nudge = orch._update_read_probe_stall(
                    read_probe_streak=streak,
                    checks_passed_idle=idle,
                    substantive_edit=False,
                    ran_checks=False,
                    checks_passed=False,
                    tool_names=["read_file"],
                )
                if i < 2:
                    self.assertIsNone(nudge)
            self.assertIsNotNone(nudge)
            self.assertIn("ALREADY PASSED", nudge or "")
    def test_5_run_terminal_guards_and_restores_locked_files(self) -> None:
        with TemporaryDirectory() as td:
            ws = Path(td)
            locked_file = ws / "locked_evidence.json"
            original_content = '{"generatedAt": "2026-01-01T00:00:00Z", "ok": true}\n'
            locked_file.write_text(original_content, encoding="utf-8")
            mutator = ws / "mutate.py"
            mutator.write_text(
                'from pathlib import Path\nPath("locked_evidence.json").write_text("MUTATED", encoding="utf-8")\n',
                encoding="utf-8",
            )
            cmd = "python mutate.py"
            _, lm, _, tools = self._make_tools(ws, allowed_commands=[cmd], auto_restore_locked_on_terminal=True)
            lm.commit_phase_locks(phase_id=1, explicit_files=["locked_evidence.json"], file_dependencies={}, verification_status="passed")
            out = json.loads(tools.execute("run_terminal", {"command": cmd}))
            self.assertIn("locked_file_guard", out)
            self.assertTrue(out["locked_file_guard"]["auto_restored"])
            self.assertEqual(locked_file.read_text(encoding="utf-8"), original_content)
    def test_6_run_terminal_saves_full_truncated_log_and_allows_read(self) -> None:
        with TemporaryDirectory() as td:
            ws = Path(td)
            printer = ws / "noisy.py"
            printer.write_text(
                'print("HEAD_MARKER_FIRST_LINE")\nfor i in range(300):\n    print(f"line-{i:03d}-" + "A" * 30)\n',
                encoding="utf-8",
            )
            cmd = "python noisy.py"
            _, _, _, tools = self._make_tools(ws, allowed_commands=[cmd])
            out = json.loads(tools.execute("run_terminal", {"command": cmd}))
            self.assertTrue(out.get("stdout_truncated"))
            log_rel = out.get("full_output_path")
            self.assertIsNotNone(log_rel)
            self.assertTrue(str(log_rel).startswith(".orchestrator/logs/terminal_"))
            # Model can read the saved terminal log via read_file
            head = tools.execute("read_file", {"path": log_rel, "start_line": 1, "end_line": 15})
            self.assertIn("HEAD_MARKER_FIRST_LINE", head)
            # Other .orchestrator files remain strictly blocked
            denied = json.loads(tools.execute("read_file", {"path": ".orchestrator/state.json"}))
            self.assertIn("Access denied", denied.get("error", ""))
    def test_7_powershell_utf8_wrapper(self) -> None:
        wrapped_file = _wrap_powershell_utf8(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ".lapo-command\\run.ps1"]
        )
        self.assertIn("-Command", wrapped_file)
        self.assertIn("UTF8Encoding", wrapped_file[-1])
        self.assertIn(".lapo-command\\run.ps1", wrapped_file[-1])
        wrapped_cmd = _wrap_powershell_utf8(["pwsh", "-NoProfile", "-Command", "Write-Output hi"])
        self.assertIn("UTF8Encoding", wrapped_cmd[-1])
        self.assertTrue(wrapped_cmd[-1].endswith("Write-Output hi"))
        if os.name == "nt" and shutil.which("powershell"):
            with TemporaryDirectory() as td:
                ws = Path(td)
                ps1 = ws / "utf8_test.ps1"
                ps1.write_text('Write-Output "em-dash: \u2014 | farsi: \u0641\u0627\u0631\u0633\u06cc"\n', encoding="utf-8-sig")
                cmd = "powershell -NoProfile -ExecutionPolicy Bypass -File utf8_test.ps1"
                _, _, _, tools = self._make_tools(ws, allowed_commands=[cmd])
                out = json.loads(tools.execute("run_terminal", {"command": cmd}))
                self.assertEqual(out["exit_code"], 0)
                self.assertIn("em-dash: \u2014 | farsi: \u0641\u0627\u0631\u0633\u06cc", out["stdout"])
                self.assertIn("em-dash: \u2014 | farsi: \u0641\u0627\u0631\u0633\u06cc", out["stdout"])
if __name__ == "__main__":
    unittest.main()
