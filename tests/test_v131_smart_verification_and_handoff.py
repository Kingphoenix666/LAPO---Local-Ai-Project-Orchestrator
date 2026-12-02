"""
Regression tests for LAPO v1.3.1 Stages 3 & 4:
- Checklist #7: Modifying source/test/config invalidates Verification Cache.
- Checklist #8: Unchanged workspace reuses verified PASS result without re-running subprocess.
- Checklist #9: Intermediate phases skip full unittest discovery; final phase runs full regression.
- Checklist #10: Genuine new test file is NOT blocked by soft Test Guard (only emits advisory when locked tests exist).
- Checklist #11: Backward compatibility with v1.3.0 saved plans/backups & legacy handoff calls.
- Visual Evidence Reuse keyed by (SHA-256 + Task + Model) with force_recheck escape hatch.
- Intelligent Handoff carries Test Inventory + Runtime Capabilities + Test Reuse Policy.
"""
from __future__ import annotations
import json
import struct
import unittest
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from lapo.config import RuntimeConfig
from lapo.core.file_lock_manager import FileLockManager
from lapo.core.multimodal import VISION_AVAILABLE
from lapo.core.orchestrator import ProjectOrchestrator
from lapo.core.orchestrator_session import build_fresh_phase_messages
from lapo.core.phase_gate import execute_phase_completion_gate
from lapo.core.phase_manager import PhaseManager
from lapo.core.verification_cache import VisualEvidenceStore
from lapo.core.verification_manager import VerificationManager
from lapo.events import EventBus
from lapo.models import PhasePlan, atomic_write_json
from lapo.tools.workspace_tools import WorkspaceTools
def _make_png(rgb: tuple[int, int, int] = (10, 120, 220)) -> bytes:
    w, h = 16, 16
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + (bytes(rgb) * w) for _ in range(h))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )
class TestV131SmartVerificationAndHandoff(unittest.TestCase):
    def test_1_cache_reuse_on_unchanged_workspace_and_invalidation_on_any_change(self) -> None:
        with TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "app.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
            (ws / "test_app.py").write_text(
                "import unittest\nfrom app import add\n"
                "class T(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(1, 2), 3)\n",
                encoding="utf-8",
            )
            cfg = RuntimeConfig(workspace_dir=ws, unattended_auto_verify=True)
            cfg.ensure_orchestrator_dirs()
            bus = EventBus()
            vm = VerificationManager(cfg, event_bus=bus)
            exec_count = 0
            orig_run = vm.run_single_allowed_command
            def counting_run(*args, **kwargs):
                nonlocal exec_count
                exec_count += 1
                return orig_run(*args, **kwargs)
            with patch.object(vm, "run_single_allowed_command", side_effect=counting_run):
                # First run executes real unittest
                s1 = vm.run_phase_checks(1, ["python -m unittest discover -v"])
                self.assertEqual(s1.status, "passed")
                self.assertEqual(exec_count, 1)
                # Checklist #8: Second run on UNCHANGED workspace reuses cached PASS without re-running subprocess
                s2 = vm.run_phase_checks(1, ["python -m unittest discover -v"])
                self.assertEqual(s2.status, "passed")
                self.assertEqual(exec_count, 1)
                self.assertIn("CACHE HIT", s2.command_results[0].stdout)
                # Checklist #7a: Editing source file invalidates cache -> MUST re-run
                (ws / "app.py").write_text("def add(a, b):\n    return a + b + 0\n", encoding="utf-8")
                s3 = vm.run_phase_checks(1, ["python -m unittest discover -v"])
                self.assertEqual(s3.status, "passed")
                self.assertEqual(exec_count, 2)
                # Checklist #7b: Editing config/test file ALSO invalidates cache -> MUST re-run
                (ws / "settings.json").write_text('{"mode": "prod"}\n', encoding="utf-8")
                s4 = vm.run_phase_checks(1, ["python -m unittest discover -v"])
                self.assertEqual(s4.status, "passed")
                self.assertEqual(exec_count, 3)
    def test_2_intermediate_phase_skips_full_discovery_and_final_phase_runs_full_regression(self) -> None:
        with TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "mod1.py").write_text("X = 1\n", encoding="utf-8")
            (ws / "test_mod1.py").write_text(
                "import unittest\nfrom mod1 import X\n"
                "class T1(unittest.TestCase):\n    def test_x(self):\n        self.assertEqual(X, 1)\n",
                encoding="utf-8",
            )
            (ws / "mod2.py").write_text("Y = 2\n", encoding="utf-8")
            cfg = RuntimeConfig(workspace_dir=ws, unattended_auto_verify=True)
            cfg.ensure_orchestrator_dirs()
            orch = ProjectOrchestrator(cfg)
            orch.phase_manager.create_plan(
                [
                    {"name": "Phase 1", "prompt": "Create mod1", "verification_commands": []},
                    {"name": "Phase 2", "prompt": "Create mod2", "verification_commands": []},
                ]
            )
            orch.phase_manager.record_modified_file("mod1.py")
            # Phase 1 (intermediate): mod1.py changed, NOT test_mod1.py -> must NOT run full `python -m unittest discover -v`
            gate1 = execute_phase_completion_gate(
                orch, {"summary": "Done P1", "files_to_lock": ["mod1.py", "test_mod1.py"]}
            )
            self.assertTrue(gate1["accepted"])
            p1_hist = orch.phase_manager.get_phase_by_id(1).verification_history[-1]
            p1_cmds = [c["command"] for c in p1_hist["command_results"]]
            self.assertNotIn("python -m unittest discover -v", p1_cmds)
            # Phase 2 (FINAL phase): MUST run full `python -m unittest discover -v` regression
            orch.phase_manager.record_modified_file("mod2.py")
            gate2 = execute_phase_completion_gate(
                orch, {"summary": "Done P2", "files_to_lock": ["mod2.py"]}
            )
            self.assertTrue(gate2["accepted"])
            self.assertTrue(gate2["project_finished"])
            p2_hist = orch.phase_manager.get_phase_by_id(2).verification_history[-1]
            p2_cmds = [c["command"] for c in p2_hist["command_results"]]
            self.assertIn("python -m unittest discover -v", p2_cmds)
    def test_3_soft_test_guard_allows_genuine_new_test_with_advisory(self) -> None:
        with TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "tests").mkdir()
            (ws / "tests" / "test_existing.py").write_text("import unittest\n", encoding="utf-8")
            cfg = RuntimeConfig(workspace_dir=ws)
            cfg.ensure_orchestrator_dirs()
            bus = EventBus()
            lm = FileLockManager(cfg, event_bus=bus)
            lm.commit_phase_locks(phase_id=1, explicit_files=["tests/test_existing.py"])
            vm = VerificationManager(cfg, event_bus=bus)
            tools = WorkspaceTools(cfg, lm, vm, event_bus=bus)
            # Checklist #10: Creating a genuine new test file MUST succeed (not blocked) with advisory
            res = json.loads(
                tools.execute(
                    "write_file",
                    {
                        "path": "tests/test_new_feature.py",
                        "content": "import unittest\nclass NewT(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(True)\n",
                    },
                )
            )
            self.assertNotIn("error", res)
            self.assertTrue((ws / "tests" / "test_new_feature.py").is_file())
            self.assertIn("test_reuse_advisory", res)
            self.assertIn("tests/test_existing.py", res["test_reuse_advisory"])
    def test_4_visual_evidence_reuse_keyed_by_sha_task_model_and_force_recheck(self) -> None:
        with TemporaryDirectory() as td:
            ws = Path(td)
            img_path = ws / "screen.png"
            img_path.write_bytes(_make_png((10, 120, 220)))
            cfg = RuntimeConfig(workspace_dir=ws, model_name="qwen3.8-vl")
            cfg.ensure_orchestrator_dirs()
            store = VisualEvidenceStore(cfg.orchestrator_dir / "visual_evidence.json")
            bus = EventBus()
            model_holder = {"name": "qwen3.8-vl"}
            tools = WorkspaceTools(
                cfg,
                FileLockManager(cfg, event_bus=bus),
                VerificationManager(cfg, event_bus=bus),
                event_bus=bus,
                get_vision_capability=lambda: VISION_AVAILABLE,
                get_model_name=lambda: model_holder["name"],
                lookup_visual_evidence=store.lookup,
            )
            # First inspection attaches image normally
            r1 = json.loads(tools.execute("inspect_image", {"path": "screen.png", "question": "Check button alignment"}))
            self.assertEqual(r1["status"], "image_attached")
            sha1 = r1["sha256"]
            tools.consume_pending_image_attachments()
            # Simulate assistant completing visual inspection
            store.record(
                phase_id=2,
                source="workspace",
                path="screen.png",
                sha256=sha1,
                task="Check button alignment",
                model_name="qwen3.8-vl",
                summary="Buttons aligned cleanly.",
            )
            # Exact same SHA + task + model -> reused without re-attaching base64
            r2 = json.loads(tools.execute("inspect_image", {"path": "screen.png", "question": "Check button alignment"}))
            self.assertEqual(r2["status"], "visual_evidence_reused")
            self.assertEqual(tools.consume_pending_image_attachments(), [])
            # Different task on same image -> MUST re-inspect (no false pass!)
            r3 = json.loads(tools.execute("inspect_image", {"path": "screen.png", "question": "Check text contrast"}))
            self.assertEqual(r3["status"], "image_attached")
            tools.consume_pending_image_attachments()
            # Different model on same image & task -> MUST re-inspect
            model_holder["name"] = "qwen3.9-vl"
            r4 = json.loads(tools.execute("inspect_image", {"path": "screen.png", "question": "Check button alignment"}))
            self.assertEqual(r4["status"], "image_attached")
            tools.consume_pending_image_attachments()
            # Same model + task + force_recheck=True -> MUST re-inspect
            model_holder["name"] = "qwen3.8-vl"
            r5 = json.loads(
                tools.execute("inspect_image", {"path": "screen.png", "question": "Check button alignment", "force_recheck": True})
            )
            self.assertEqual(r5["status"], "image_attached")
            tools.consume_pending_image_attachments()
            # Modified image bytes (new SHA-256) -> MUST re-inspect
            img_path.write_bytes(_make_png((240, 20, 20)))
            r6 = json.loads(tools.execute("inspect_image", {"path": "screen.png", "question": "Check button alignment"}))
            self.assertEqual(r6["status"], "image_attached")
    def test_5_intelligent_handoff_and_v130_backward_compatibility(self) -> None:
        with TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "test_core.py").write_text("import unittest\n", encoding="utf-8")
            cfg = RuntimeConfig(workspace_dir=ws, model_name="qwen-test")
            cfg.ensure_orchestrator_dirs()
            # Checklist #11: Load a legacy v1.3.0 phase_execution_plan.json (without any v1.3.1 fields)
            legacy_plan = {
                "plan_id": "legacy_v130",
                "workspace": str(ws),
                "active_phase_id": 1,
                "completed_phase_ids": [],
                "phases": [
                    {"id": 1, "name": "Build Core", "prompt": "Build core", "verification_commands": []},
                    {"id": 2, "name": "Finish", "prompt": "Finish", "verification_commands": []},
                ],
            }
            atomic_write_json(cfg.orchestrator_dir / "phase_execution_plan.json", legacy_plan)
            orch = ProjectOrchestrator(cfg)
            loaded = orch.phase_manager.load()
            self.assertIsNotNone(loaded)
            self.assertEqual(loaded.plan_id, "legacy_v130")
            orch._system_prompt = orch.phase_manager.build_system_prompt("auto")
            self.assertIn("TEST REUSE & VERIFICATION EFFICIENCY POLICY", orch._system_prompt)
            msgs = build_fresh_phase_messages(orch)
            handoff = msgs[1]["content"]
            self.assertIn("RUNTIME CAPABILITIES & PHASE VERIFICATION MODE", handoff)
            self.assertIn("intermediate_targeted", handoff)
            self.assertIn("TEST INVENTORY & VERIFICATION CACHE", handoff)
            self.assertIn("test_core.py", handoff)
if __name__ == "__main__":
    unittest.main()