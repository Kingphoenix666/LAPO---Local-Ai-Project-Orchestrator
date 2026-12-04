"""Focused regression tests for LAPO v1.4.1 follow-up fixes."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from lapo.config import RuntimeConfig
from lapo.core.orchestrator_guards import sanitize_assistant_message_with_metrics
from lapo.core.turn_executor import handle_tool_turn
from lapo.events import EventBus
from lapo.tools.workspace_tools import WorkspaceTools
from lapo.ui.phase_editor import PhaseEditor


class _FakeLockManager:
    def check_write_permission(self, rel_posix: str, is_existing: bool, is_placeholder: bool):
        return True, ""

    def mark_modified(self, rel_posix: str) -> None:
        pass

    def record_read(self, rel_posix: str) -> None:
        pass

    def list_locks_dicts(self):
        return []


class _FakeVerificationManager:
    def __init__(self, fp: str = "fp_1") -> None:
        self.fp = fp

    def compute_worktree_fingerprint(self) -> str:
        return self.fp


class TestV141Fixes(unittest.TestCase):
    def test_native_write_file_receipt_is_pending(self) -> None:
        big = "x = 1\n" * 400
        raw = {
            "role": "assistant",
            "tool_calls": [
                {"id": "c1", "function": {"name": "write_file", "arguments": json.dumps({"path": "a.py", "content": big})}}
            ],
        }
        msg, stripped = sanitize_assistant_message_with_metrics(raw)
        self.assertGreater(stripped, 0)
        compacted_content = json.loads(msg["tool_calls"][0]["function"]["arguments"])["content"]
        self.assertIn("WRITE STATUS: PENDING", compacted_content)
        self.assertNotIn("ALREADY sent & written to disk", compacted_content)

    def test_inline_compaction_only_marks_actually_written_files(self) -> None:
        big_ok = "def ok():\n    return 1\n" * 100
        big_fail = "def fail():\n    return 0\n" * 100
        raw = {
            "role": "assistant",
            "content": (
                f'<file path="good.py">{big_ok}</file>\n'
                f'<file path="blocked.py">{big_fail}</file>'
            ),
        }
        msg, _ = sanitize_assistant_message_with_metrics(raw, inline_written=["good.py"])
        text = msg["content"]
        self.assertIn('<file path="good.py">[compacted from history:', text)
        self.assertIn("WRITE STATUS: SUCCESS", text)
        self.assertIn(f'<file path="blocked.py">{big_fail}</file>', text)

    def test_large_file_override_requires_non_empty_reason(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            cfg = RuntimeConfig(
                workspace_dir=ws,
                large_file_rewrite_guard_enabled=True,
                large_file_rewrite_min_bytes=100,
                large_file_rewrite_min_lines=5,
            )
            (ws / "big.py").write_text("line = 1\n" * 30, encoding="utf-8")
            wt = WorkspaceTools(cfg, _FakeLockManager(), _FakeVerificationManager(), EventBus())
            with self.assertRaisesRegex(ValueError, "LARGE_FILE_REWRITE_REASON_REQUIRED"):
                wt._perform_safe_write("big.py", "line = 2\n" * 30, source="write_file", allow_full_rewrite=True, rewrite_reason="   ")
            res = wt._perform_safe_write("big.py", "line = 2\n" * 30, source="write_file", allow_full_rewrite=True, rewrite_reason="Full schema migration")
            self.assertEqual(res["status"], "ok")

    def test_combined_run_checks_then_mutating_terminal_invalidates_post_green(self) -> None:
        vm = _FakeVerificationManager(fp="fp_clean")

        class _Tools:
            def execute(self, name, args):
                if name == "run_checks":
                    return json.dumps({"status": "passed", "worktree_fingerprint": "fp_clean"})
                if name == "run_terminal":
                    vm.fp = "fp_dirty"
                    return json.dumps({"exit_code": 0})
                return "{}"

        orch = SimpleNamespace(
            _messages=[],
            events=EventBus(),
            usage_ledger=SimpleNamespace(record_history_compaction_savings=lambda n: None, record_tool_calls=lambda n: None),
            tools=_Tools(),
            verification_manager=vm,
            phase_manager=SimpleNamespace(get_active_phase=lambda: SimpleNamespace(id=1, phase_mode="implement", report_paths=[])),
            _phase_transitioned_this_turn=False,
            _project_finished=False,
            _last_passed_checks_fp=None,
            _is_substantive_path=lambda p: True,
            _record_edit_and_check_thrashing=lambda *a, **kw: None,
            _update_read_probe_stall=lambda **kw: (0, bool(kw["checks_passed"]) if kw["ran_checks"] else kw["checks_passed_idle"], None),
        )
        calls = [
            {"id": "t1", "function": {"name": "run_checks", "arguments": "{}"}},
            {"id": "t2", "function": {"name": "run_terminal", "arguments": json.dumps({"command": "echo hi > a.txt"})}},
        ]
        _, _, _, idle = handle_tool_turn(
            orch,
            native_tool_calls=calls,
            text_tool_calls=[],
            inline_written=[],
            inline_errors=[],
            wrote_or_tested=False,
            consecutive_json_errors=0,
            file_edit_streak={},
            read_probe_streak=0,
            checks_passed_idle=False,
        )
        self.assertFalse(idle)
        self.assertIsNone(orch._last_passed_checks_fp)

    def test_audit_duplicate_probe_distinguishes_modified_file_hash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            target = ws / "app.py"
            target.write_text("v = 1\n", encoding="utf-8")
            seen_flags = []

            class _Tools:
                def _resolve_workspace_path(self, rel):
                    return ws / rel, rel

                def execute(self, name, args):
                    return json.dumps({"content": target.read_text(encoding="utf-8")})

            orch = SimpleNamespace(
                _messages=[],
                events=EventBus(),
                usage_ledger=SimpleNamespace(record_history_compaction_savings=lambda n: None, record_tool_calls=lambda n: None),
                tools=_Tools(),
                config=SimpleNamespace(workspace_dir=ws),
                verification_manager=_FakeVerificationManager(),
                phase_manager=SimpleNamespace(get_active_phase=lambda: SimpleNamespace(id=1, phase_mode="audit", report_paths=["report.md"])),
                _phase_transitioned_this_turn=False,
                _project_finished=False,
                _last_passed_checks_fp=None,
                _audit_seen_probes=set(),
                _audit_total_probes=0,
                _is_substantive_path=lambda p: True,
                _record_edit_and_check_thrashing=lambda *a, **kw: None,
                _update_read_probe_stall=lambda **kw: (seen_flags.append(kw["is_duplicate_probe"]) or 0, False, None),
            )
            call = [{"id": "r1", "function": {"name": "read_file", "arguments": json.dumps({"path": "app.py", "start_line": 1, "end_line": 5})}}]
            # First read: not duplicate
            handle_tool_turn(orch, native_tool_calls=call, text_tool_calls=[], inline_written=[], inline_errors=[], wrote_or_tested=False, consecutive_json_errors=0, file_edit_streak={}, read_probe_streak=0, checks_passed_idle=False)
            # Second read, unchanged file: duplicate
            handle_tool_turn(orch, native_tool_calls=call, text_tool_calls=[], inline_written=[], inline_errors=[], wrote_or_tested=False, consecutive_json_errors=0, file_edit_streak={}, read_probe_streak=0, checks_passed_idle=False)
            # Modify file, third read: NOT duplicate because sha256 changed
            target.write_text("v = 2\n", encoding="utf-8")
            handle_tool_turn(orch, native_tool_calls=call, text_tool_calls=[], inline_written=[], inline_errors=[], wrote_or_tested=False, consecutive_json_errors=0, file_edit_streak={}, read_probe_streak=0, checks_passed_idle=False)
            self.assertEqual(seen_flags, [False, True, False])

    def test_phase_editor_report_paths_parser(self) -> None:
        parsed = PhaseEditor._parse_report_paths(r"reports\audit.md, ./docs/findings.md; reports/audit.md, ")
        self.assertEqual(parsed, ["reports/audit.md", "docs/findings.md"])


if __name__ == "__main__":
    unittest.main()