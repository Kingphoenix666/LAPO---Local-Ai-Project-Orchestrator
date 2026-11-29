"""Unit tests for RecoveryManager (plan identity & crash resume) and UsageLedger (no double-counting)."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from lapo.config import RuntimeConfig
from lapo.core.phase_manager import PhaseManager
from lapo.core.recovery_manager import RecoveryManager
from lapo.core.usage_ledger import UsageLedger


class TestRecoveryAndLedger(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name)
        self.cfg = RuntimeConfig(workspace_dir=self.ws, model_name="test-model")
        self.cfg.ensure_orchestrator_dirs()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_recovery_plan_identity_and_journal_trim(self) -> None:
        pm = PhaseManager(self.cfg)
        plan = pm.create_plan([{"name": "P1", "prompt": "Build A"}, {"name": "P2", "prompt": "Build B"}])

        rm = RecoveryManager(self.cfg)
        # Save journal with a trailing empty assistant stub (crash artifact)
        rm.save_journal(
            [
                {"role": "system", "content": "SYS"},
                {"role": "user", "content": "BOOT"},
                {"role": "assistant", "content": ""},
            ]
        )
        loaded_journal = rm.load_journal()
        assert loaded_journal is not None
        self.assertEqual(len(loaded_journal), 2)

        # Matching plan_id is resumable
        insp_ok = rm.inspect_workspace(expected_plan_id=plan.plan_id)
        self.assertTrue(insp_ok.can_resume)

        # Mismatched plan_id MUST NOT resume blindly
        insp_mismatch = rm.inspect_workspace(expected_plan_id="sha256:different")
        self.assertTrue(insp_mismatch.has_existing_session)
        self.assertFalse(insp_mismatch.can_resume)

        # Archive moves `.orchestrator/` cleanly
        archived = rm.archive_previous_session()
        assert archived is not None
        self.assertTrue(archived.is_dir())
        self.assertFalse(self.cfg.orchestrator_dir.exists())

    def test_usage_ledger_does_not_double_count_reasoning_tokens(self) -> None:
        pm = PhaseManager(self.cfg)
        plan = pm.create_plan([{"name": "P1", "prompt": "Task"}])

        ledger = UsageLedger(self.cfg)
        ledger.mark_started(detected_ctx=32768)

        # Case 1: OpenAI/Strata style where reasoning_tokens is INSIDE completion_tokens
        ledger.record_turn(
            usage={
                "prompt_tokens": 1000,
                "completion_tokens": 500,
                "completion_tokens_details": {"reasoning_tokens": 300},
                "total_tokens": 1500,
            },
            timings={},
            reasoning_text="thinking...",
            content_text="answer",
        )
        self.assertEqual(ledger.data["prompt_tokens"], 1000)
        self.assertEqual(ledger.data["completion_tokens"], 500)
        self.assertEqual(ledger.data["reasoning_tokens"], 300)
        # Total MUST be 1500, NOT 1800!
        self.assertEqual(ledger.data["total_tokens"], 1500)

        json_path, md_path, report_obj, md_text = ledger.generate_final_reports(
            plan=plan, locked_files=[], live_requests=[]
        )
        self.assertTrue(json_path.is_file())
        self.assertTrue(md_path.is_file())
        self.assertEqual(report_obj["tokens"]["output_write_tokens_excluding_reasoning"], 200)
        self.assertIn("No Double-Counting", md_text)

    def test_atomic_write_retries_transient_winerror_and_cleans_tmp(self) -> None:
        from lapo.models import atomic_write_text

        target = self.ws / "state.json"
        real_replace = os.replace
        calls = {"n": 0}

        def flaky_replace(src, dst):
            calls["n"] += 1
            if calls["n"] <= 2:
                raise PermissionError(13, "Access is denied")
            return real_replace(src, dst)

        with mock.patch("lapo.models.os.replace", side_effect=flaky_replace), mock.patch("lapo.models.time.sleep"):
            atomic_write_text(target, '{"ok": true}', max_retries=5, retry_delay_s=0.01)

        self.assertEqual(calls["n"], 3)
        self.assertEqual(target.read_text(encoding="utf-8"), '{"ok": true}')

        # Permanent failure cleans up temp files
        with mock.patch("lapo.models.os.replace", side_effect=PermissionError(13, "Locked")), mock.patch(
            "lapo.models.time.sleep"
        ):
            with self.assertRaises(PermissionError):
                atomic_write_text(target, '{"ok": false}', max_retries=2, retry_delay_s=0.01)

        leftover_tmps = list(self.ws.glob("*.tmp"))
        self.assertEqual(leftover_tmps, [])

    def test_usage_ledger_save_is_non_fatal_on_permission_error(self) -> None:
        from lapo.events import EventBus

        bus = EventBus()
        captured = []
        bus.subscribe(lambda ev: captured.append(ev))
        ledger = UsageLedger(self.cfg, event_bus=bus)

        with mock.patch("lapo.core.usage_ledger.atomic_write_json", side_effect=PermissionError(13, "WinError 5")):
            ok = ledger.save()

        self.assertFalse(ok)
        self.assertEqual(ledger.save_warning_count, 1)
        self.assertTrue(any("USAGE LEDGER WARNING" in ev.message for ev in captured))


if __name__ == "__main__":
    unittest.main()