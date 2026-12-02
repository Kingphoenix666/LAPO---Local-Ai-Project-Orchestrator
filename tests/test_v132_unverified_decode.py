"""Focused regression tests for LAPO v1.3.2 Fix #3: Unverified Image Decode Errors."""
from __future__ import annotations
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from lapo.config import RuntimeConfig
from lapo.core.multimodal import VISION_AVAILABLE
from lapo.core.orchestrator import ProjectOrchestrator
from lapo.core.orchestrator_session import finalize_session_reports
class TestV132UnverifiedDecodeTracking(unittest.TestCase):
    def test_local_image_decode_error_recorded_distinctly_in_unverified_report(self) -> None:
        with TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "broken.png").write_text("not a real png file", encoding="utf-8")
            cfg = RuntimeConfig(workspace_dir=ws, model_name="qwen-vl")
            cfg.ensure_orchestrator_dirs()
            orch = ProjectOrchestrator(cfg)
            orch.phase_manager.create_plan([{"name": "P1", "prompt": "Check UI", "verification_commands": []}])
            orch.adapter.vision_capability = VISION_AVAILABLE
            orch.adapter.vision_source = "props.modalities.vision"
            res = json.loads(orch.tools.execute("inspect_image", {"path": "broken.png", "question": "Check logo"}))
            self.assertEqual(res.get("error_code"), "IMAGE_DECODE_ERROR")
            self.assertIs(res.get("verified"), False)
            self.assertEqual(orch.adapter.vision_capability, VISION_AVAILABLE)
            unv_path = cfg.orchestrator_dir / "unverified_visual_checks.json"
            self.assertTrue(unv_path.is_file())
            unv = json.loads(unv_path.read_text(encoding="utf-8"))
            self.assertEqual(len(unv), 1)
            self.assertEqual(unv[0]["reason"], "image_decode_error")
            self.assertEqual(unv[0]["status"], "unverified_image_decode_error")
            self.assertEqual(unv[0]["path"], "broken.png")
            orch._project_finished = True
            with patch.object(orch.adapter, "fetch_strata_metrics", return_value=None):
                outcome = finalize_session_reports(orch)
            self.assertEqual(outcome["report"]["unverified_visual_tasks"][0]["status"], "unverified_image_decode_error")
            self.assertIn("unverified_image_decode_error", outcome["report_markdown"])
            self.assertIn("broken.png", outcome["report_markdown"])
if __name__ == "__main__":
    unittest.main()