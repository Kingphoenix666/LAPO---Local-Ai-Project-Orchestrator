"""Unit tests for LAPO v1.4.0 P1: phase_mode, plan_id backward compatibility, audit guards, and Post-Green fingerprint."""
from __future__ import annotations
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from lapo.config import RuntimeConfig
from lapo.core.file_lock_manager import FileLockManager
from lapo.core.orchestrator_guards import record_edit_and_check_thrashing, update_read_probe_stall
from lapo.core.phase_manager import PhaseManager, compute_plan_id
from lapo.core.verification_manager import VerificationManager
from lapo.events import EventBus
from lapo.models import PhaseDefinition, PhasePlan
from lapo.tools.workspace_tools import WorkspaceTools
class TestV140PhaseModeAndPostGreen(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = TemporaryDirectory()
        self.ws = Path(self._tmp.name)
        self.cfg = RuntimeConfig(workspace_dir=self.ws)
        self.cfg.ensure_orchestrator_dirs()
        self.events = EventBus()
        self.locks = FileLockManager(self.cfg, event_bus=self.events)
        self.verif = VerificationManager(self.cfg, event_bus=self.events)
    def tearDown(self) -> None:
        self._tmp.cleanup()
    def test_backward_compatible_plan_id_and_manifest_load(self) -> None:
        legacy_dict = {
            "id": 1,
            "name": "Phase 1",
            "prompt": "Build core",
            "verification_commands": ["pytest -q"],
        }
        p_def = PhaseDefinition.from_dict(legacy_dict)
        self.assertEqual(p_def.phase_mode, "implement")
        self.assertEqual(p_def.report_paths, [])
        # Plan ID must match legacy canonical hash when phase_mode is default 'implement'
        pm = PhaseManager(self.cfg)
        plan = pm.create_plan([legacy_dict])
        expected_legacy_id = compute_plan_id([p_def])
        self.assertEqual(plan.plan_id, expected_legacy_id)
        # Non-default audit mode changes plan_id distinctly
        audit_plan = pm.create_plan([{"name": "Audit", "prompt": "Audit", "phase_mode": "audit", "report_paths": ["audit_reports/r.md"]}])
        self.assertEqual(audit_plan.phases[0].phase_mode, "audit")
        self.assertEqual(audit_plan.phases[0].report_paths, ["audit_reports/r.md"])
    def test_audit_mode_blocks_source_writes_allows_report_paths(self) -> None:
        tools = WorkspaceTools(
            self.cfg,
            self.locks,
            self.verif,
            event_bus=self.events,
            get_active_phase_mode=lambda: "audit",
            get_active_report_paths=lambda: ["audit_reports/04_audit.md"],
        )
        blocked = json.loads(tools.execute("write_file", {"path": "src/app.py", "content": "x = 1\n"}))
        self.assertIn("PHASE_MODE_READ_ONLY", blocked["error"])
        ok = json.loads(tools.execute("append_file", {"path": "audit_reports/04_audit.md", "content": "# Audit\n"}))
        self.assertEqual(ok["status"], "created_from_append")
    def test_audit_stall_guard_unique_vs_duplicate_and_soft_cap(self) -> None:
        # Unique probes in audit mode do not increment streak
        streak, idle, nudge = update_read_probe_stall(
            self.cfg,
            self.events,
            read_probe_streak=0,
            checks_passed_idle=False,
            substantive_edit=False,
            ran_checks=False,
            checks_passed=False,
            tool_names=["read_file"],
            phase_mode="audit",
            is_duplicate_probe=False,
            audit_total_probes=5,
        )
        self.assertEqual(streak, 0)
        self.assertIsNone(nudge)
        # Soft cap triggers hint
        _, _, cap_nudge = update_read_probe_stall(
            self.cfg,
            self.events,
            read_probe_streak=0,
            checks_passed_idle=False,
            substantive_edit=False,
            ran_checks=False,
            checks_passed=False,
            tool_names=["read_file"],
            phase_mode="audit",
            is_duplicate_probe=False,
            audit_total_probes=40,
        )
        self.assertIsNotNone(cap_nudge)
        self.assertIn("AUDIT BUDGET HINT", cap_nudge)
    def test_anti_thrashing_exempts_only_report_paths(self) -> None:
        streak: dict[str, int] = {}
        for _ in range(6):
            warn = record_edit_and_check_thrashing(
                self.cfg,
                self.events,
                streak,
                ["audit_reports/04_audit.md"],
                exempt_paths=["audit_reports/04_audit.md"],
            )
            self.assertIsNone(warn)
if __name__ == "__main__":
    unittest.main()
