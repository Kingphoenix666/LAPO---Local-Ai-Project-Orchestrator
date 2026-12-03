"""
Automated regression tests for the 14 final LAPO v1.3.0 improvements.
"""
from __future__ import annotations
import json
import os
import tkinter as tk
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from tkinter import ttk
from lapo.config import BackupConfig, RuntimeConfig, TerminalConfig
from lapo.core.file_lock_manager import FileLockManager
from lapo.core.orchestrator import ProjectOrchestrator
from lapo.core.orchestrator_guards import (
    extract_compact_symbol_summary,
    is_terminal_log_read_path,
    sanitize_assistant_message_with_metrics,
    update_read_probe_stall,
)
from lapo.core.terminal_runner import (
    AUTO_APPROVE_LOW_RISK_NOTE_TOKEN,
    TerminalApprovalRequest,
    TerminalRunner,
)
from lapo.core.verification_manager import VerificationManager
from lapo.events import EventBus
from lapo.models import read_json_safe
from lapo.tools.workspace_tools import WorkspaceTools
from lapo.ui.treeview_helpers import TreeviewEnhancer
class TestV130FinalPolish(unittest.TestCase):
    def test_1_patch_file_rejects_missing_replacement_snippet_without_deleting(self) -> None:
        with TemporaryDirectory() as td:
            ws = Path(td)
            target = ws / "app.py"
            original = "def greet():\n    return 'hello'\n"
            target.write_text(original, encoding="utf-8")
            cfg = RuntimeConfig(workspace_dir=ws)
            cfg.ensure_orchestrator_dirs()
            bus = EventBus()
            lm = FileLockManager(cfg, event_bus=bus)
            vm = VerificationManager(cfg, event_bus=bus)
            tools = WorkspaceTools(cfg, lm, vm, event_bus=bus)
            # Missing replacement_snippet must be rejected without touching the file
            raw_res = tools.execute(
                "patch_file",
                {
                    "path": "app.py",
                    "target_snippet": "return 'hello'",
                    "content": "return 'world'",
                },
            )
            res = json.loads(raw_res)
            self.assertIn("PATCH_MISSING_REPLACEMENT", res["error"])
            self.assertIn("content", res["error"])
            self.assertEqual(target.read_text(encoding="utf-8"), original)
            # Satisfy READ-BEFORE-EDIT protection, then verify explicit empty string deletion works
            tools.execute("read_file", {"path": "app.py"})
            ok_res = json.loads(
                tools.execute(
                    "patch_file",
                    {
                        "path": "app.py",
                        "target_snippet": "    return 'hello'\n",
                        "replacement_snippet": "",
                    },
                )
            )
            self.assertEqual(ok_res.get("status"), "patched", f"Unexpected patch result: {ok_res}")
            self.assertEqual(target.read_text(encoding="utf-8"), "def greet():\n")
    def test_2_compaction_stub_preserves_legacy_markers_and_embeds_symbols(self) -> None:
        py_src = (
            "__all__ = ['CSV_HEADERS', 'to_csv', 'Exporter']\n"
            "CSV_HEADERS = ('id', 'amount')\n"
            "class Exporter:\n    pass\n"
            "def to_csv(rows):\n    return ''\n"
            + ("# filler line\n" * 150)
        )
        summary = extract_compact_symbol_summary(py_src, path_lbl="ledger/exporter.py")
        self.assertIn("__all__=[CSV_HEADERS, to_csv, Exporter]", summary)
        self.assertIn("class Exporter", summary)
        self.assertIn("def to_csv", summary)
        raw_msg = {
            "role": "assistant",
            "tool_calls": [
                {
                    "id": "call_1",
                    "function": {
                        "name": "write_file",
                        "arguments": json.dumps({"path": "ledger/exporter.py", "content": py_src}),
                    },
                }
            ],
        }
        sanitized, saved = sanitize_assistant_message_with_metrics(raw_msg)
        self.assertGreater(saved, 500)
        stub = json.loads(sanitized["tool_calls"][0]["function"]["arguments"])["content"]
        self.assertIn("ORCHESTRATOR COMPACTED", stub)
        self.assertIn("ALREADY sent & written to disk", stub)
        self.assertIn("Do NOT re-read to verify", stub)
        self.assertIn("Top-level symbols:", stub)
        self.assertIn("to_csv", stub)
    def test_3_stall_guard_exempts_terminal_log_reads(self) -> None:
        self.assertTrue(is_terminal_log_read_path(".orchestrator/logs/terminal_12345.log"))
        self.assertTrue(is_terminal_log_read_path("./.orchestrator\\logs\\terminal_99.log"))
        self.assertFalse(is_terminal_log_read_path("ledger/cli.py"))
        with TemporaryDirectory() as td:
            cfg = RuntimeConfig(workspace_dir=Path(td), max_read_probe_streak=4)
            bus = EventBus()
            streak, idle, nudge = update_read_probe_stall(
                cfg,
                bus,
                read_probe_streak=3,
                checks_passed_idle=False,
                substantive_edit=False,
                ran_checks=False,
                checks_passed=False,
                tool_names=["read_file"],
                exempt_terminal_log_read=True,
            )
            self.assertEqual(streak, 3)
            self.assertFalse(idle)
            self.assertIsNone(nudge)
    def test_4_terminal_runner_low_risk_auto_approve_per_phase(self) -> None:
        with TemporaryDirectory() as td:
            ws = Path(td)
            cfg = RuntimeConfig(
                workspace_dir=ws,
                terminal=TerminalConfig(profile="approved_full_access", shell="auto"),
            )
            cfg.ensure_orchestrator_dirs()
            runner = TerminalRunner(cfg, event_bus=EventBus())
            prompts_seen: list[str] = []
            def _approver(req: TerminalApprovalRequest):
                prompts_seen.append(req.command)
                return True, f"Approved {AUTO_APPROVE_LOW_RISK_NOTE_TOKEN}"
            r1 = runner.run_full_access_command(
                'python -c "print(1)"',
                env=dict(os.environ),
                phase_id=2,
                approval_callback=_approver,
            )
            self.assertTrue(r1.passed)
            self.assertEqual(len(prompts_seen), 1)
            r2 = runner.run_full_access_command(
                'python -c "print(2)"',
                env=dict(os.environ),
                phase_id=2,
                approval_callback=_approver,
            )
            self.assertTrue(r2.passed)
            self.assertEqual(len(prompts_seen), 1)
            runner.clear_low_risk_auto_approve(2)
            r3 = runner.run_full_access_command(
                'python -c "print(3)"',
                env=dict(os.environ),
                phase_id=2,
                approval_callback=_approver,
            )
            self.assertTrue(r3.passed)
            self.assertEqual(len(prompts_seen), 2)
    def test_5_stop_save_snapshot_and_milestone_resumable_metadata(self) -> None:
        with TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "main.py").write_text("print('ok')\n", encoding="utf-8")
            cfg = RuntimeConfig(
                workspace_dir=ws,
                backup=BackupConfig(enabled=True, storage_mode="workspace"),
            )
            cfg.ensure_orchestrator_dirs()
            orch = ProjectOrchestrator(cfg)
            plan = orch.phase_manager.create_plan(
                [
                    {"name": "Phase One", "prompt": "Build part 1", "verification_commands": []},
                    {"name": "Phase Two", "prompt": "Build part 2", "verification_commands": []},
                ]
            )
            self.assertEqual(plan.active_phase_id, 1)
            gate_res = orch._handle_complete_phase_gate(
                {"summary": "Done P1", "files_to_lock": ["main.py"]}
            )
            self.assertTrue(gate_res["accepted"])
            self.assertFalse(gate_res["project_finished"])
            stop_rec = orch.backup_manager.create_snapshot(
                phase_id=2,
                kind="stop_save",
                note="Latest Active [Stop & Save] \u2014 Phase 2 (Phase Two)",
            )
            self.assertIsNotNone(stop_rec)
            assert stop_rec is not None
            self.assertEqual(stop_rec.kind, "stop_save")
            self.assertTrue(stop_rec.resumable)
            self.assertFalse(stop_rec.session_finished)
            snaps = orch.backup_manager.list_snapshots()
            p1_milestone = [s for s in snaps if s.kind == "milestone" and s.phase_id == 1][0]
            self.assertTrue(p1_milestone.resumable)
            self.assertFalse(p1_milestone.session_finished)
            self.assertEqual(p1_milestone.active_phase_id, 2)
            self.assertIn("Ready for Phase 2", p1_milestone.note)
            gate_res2 = orch._handle_complete_phase_gate({"summary": "Done P2", "files_to_lock": []})
            self.assertTrue(gate_res2["project_finished"])
            snaps_after = orch.backup_manager.list_snapshots()
            p2_milestone = [s for s in snaps_after if s.kind == "milestone" and s.phase_id == 2][0]
            self.assertTrue(p2_milestone.session_finished)
            self.assertFalse(p2_milestone.resumable)
            self.assertIn("[Project Finished]", p2_milestone.note)
    def test_6_live_settings_hot_reload_on_orchestrator(self) -> None:
        with TemporaryDirectory() as td:
            ws = Path(td)
            cfg = RuntimeConfig(
                workspace_dir=ws,
                read_timeout_s=1200,
                terminal=TerminalConfig(profile="approved_full_access", command_timeout_s=120),
                backup=BackupConfig(enabled=True, periodic_interval_value=5, periodic_interval_unit="minutes"),
            )
            orch = ProjectOrchestrator(cfg)
            updated = RuntimeConfig(
                workspace_dir=ws,
                read_timeout_s=2400,
                primary_proxy="http://127.0.0.1:7890",
                fallback_proxy="socks5h://127.0.0.1:1080",
                route_api_via_proxy=True,
                terminal=TerminalConfig(
                    profile="trusted_full_access",
                    trusted_full_access_acknowledged=True,
                    command_timeout_s=300,
                ),
                backup=BackupConfig(enabled=True, periodic_interval_value=15, periodic_interval_unit="minutes"),
            )
            changes = orch.apply_live_settings(updated)
            self.assertIn("primary_proxy='http://127.0.0.1:7890'", changes)
            self.assertIn("read_timeout_s=2400", changes)
            self.assertIn("terminal.profile='trusted_full_access'", changes)
            self.assertIn("backup.periodic_interval_value=15", changes)
            self.assertEqual(orch.config.terminal.profile, "trusted_full_access")
            self.assertTrue(orch.config.terminal.trusted_full_access_acknowledged)
            self.assertEqual(orch.config.terminal.command_timeout_s, 300)
            self.assertEqual(orch.config.backup.periodic_interval_value, 15)
    def _new_tk_root(self) -> tk.Tk:
        import gc
        import time

        last_err: Exception | None = None
        for _ in range(3):
            try:
                root = tk.Tk()
                root.withdraw()
                return root
            except tk.TclError as err:
                last_err = err
                gc.collect()
                time.sleep(0.05)
        self.skipTest(f"Tk display not available in headless environment: {last_err}")

    def test_7_treeview_enhancer_zebra_sort_and_autofit(self) -> None:
        root = self._new_tk_root()
        try:
            tree = ttk.Treeview(root, columns=("phase", "size", "name"), show="headings")
            tree.heading("phase", text="Phase")
            tree.heading("size", text="Size")
            tree.heading("name", text="Name")
            tree.insert("", "end", iid="r1", values=("Phase 10", "2.0 MB", "zebra.py"))
            tree.insert("", "end", iid="r2", values=("Phase 2", "50.0 KB", "alpha_very_long_filename_module.py"))
            tree.insert("", "end", iid="r3", values=("Phase 1", "1.5 MB", "beta.py"))
            enhancer = TreeviewEnhancer(tree)
            enhancer.reapply_zebra_tags()
            self.assertIn("evenrow", tree.item("r1", "tags"))
            self.assertIn("oddrow", tree.item("r2", "tags"))
            enhancer.sort_by_column("phase", ascending=True)
            self.assertEqual(list(tree.get_children("")), ["r3", "r2", "r1"])
            self.assertTrue(tree.heading("phase", "text").endswith("\u25b2"))
            enhancer.sort_by_column("size", ascending=True)
            self.assertEqual(list(tree.get_children("")), ["r2", "r3", "r1"])
            tree.column("name", width=60)
            fitted_w = enhancer.autofit_column("name")
            self.assertGreater(fitted_w, 140)
        finally:
            try:
                root.update_idletasks()
            except tk.TclError:
                pass
            root.destroy()

    def test_8_read_json_safe_handles_utf8_bom(self) -> None:
        with TemporaryDirectory() as td:
            p = Path(td) / "bom.json"
            p.write_text('{"ok": true, "phase": 1}', encoding="utf-8-sig")
            parsed = read_json_safe(p)
            self.assertEqual(parsed, {"ok": True, "phase": 1})

    def test_9_last_column_expands_for_long_row_text(self) -> None:
        root = self._new_tk_root()
        try:
            tree = ttk.Treeview(root, columns=("phase", "note"), show="headings")
            tree.heading("phase", text="Phase")
            tree.heading("note", text="Note")
            tree.column("phase", width=80, stretch=False)
            tree.column("note", width=180, stretch=True)
            enhancer = TreeviewEnhancer(tree)
            long_note = "Phase 3 (Analytics, Packaging & README) completed (passed) " + ("details " * 20)
            tree.insert("", "end", iid="r1", values=("Phase 3", long_note))
            enhancer.reapply_zebra_tags()
            self.assertFalse(bool(tree.column("note", "stretch")))
            self.assertGreater(int(tree.column("note", "width")), 600)
        finally:
            try:
                root.update_idletasks()
            except tk.TclError:
                pass
            root.destroy()


if __name__ == "__main__":
    unittest.main()