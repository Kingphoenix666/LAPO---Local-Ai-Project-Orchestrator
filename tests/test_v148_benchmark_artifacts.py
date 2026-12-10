"""Offline unit tests for v1.4.8 Workstream D (lapo.benchmark_artifacts)."""
from __future__ import annotations
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from lapo import benchmark_artifacts as ba
VALID_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <script type="importmap">
  {
    "imports": {
      "three": "https://unpkg.com/three@0.170.0/build/three.module.js"
    }
  }
  </script>
</head>
<body>
  <div id="canvas-container"></div>
  <script type="module">
    import * as THREE from 'three';
    console.log(THREE);
  </script>
</body>
</html>
"""
def _write_valid_usage(run_dir: Path, phases: int = 2, all_completed: bool = True) -> None:
    phase_entries = [
        {
            "phase_id": i,
            "phase_name": f"Phase {i}",
            "phase_status": "completed" if (all_completed or i < phases) else "failed",
            "telemetry_status": "unavailable",
        }
        for i in range(1, phases + 1)
    ]
    (run_dir / "usage.json").write_text(
        json.dumps(
            {
                "active_model": "qwen4-35b-a3b-gsq-rco-iq3_xxs",
                "engine_version": "0.1.77",
                "started_at": "2026-12-10T06:00:00+00:00",
                "ended_at": "2026-12-10T07:00:00+00:00",
                "elapsed_seconds": 3600.0,
                "prompt_tokens": 5000,
                "completion_tokens": 1800,
                "request_count": 20,
                "strata_telemetry_delta": None,
                "system_hardware_snapshot": None,
                "phase_engine_telemetry": phase_entries,
            }
        ),
        encoding="utf-8",
    )
class TestV148BenchmarkArtifacts(unittest.TestCase):
    def test_valid_run_without_evidence_reports_missing_evidence_separately(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rd = Path(tmp)
            _write_valid_usage(rd, phases=2)
            (rd / "realistic-3d-flower.html").write_text(VALID_HTML, encoding="utf-8")
            rep = ba.validate_benchmark_run(run_dir=rd, expected_phases=2)
            self.assertEqual(rep["validation_status"], "passed_with_missing_evidence")
            self.assertEqual(rep["checks_failed"], [])
            self.assertTrue(len(rep["missing_evidence"]) >= 2)
            self.assertEqual(
                rep["html_artifact"]["external_dependencies"],
                ["https://unpkg.com/three@0.170.0/build/three.module.js"],
            )
            self.assertFalse(rep["html_artifact"]["offline_self_contained"])
            self.assertEqual(rep["usage_summary"]["end_to_end_completion_tok_s"], 0.5)
    def test_sha256_match_and_mismatch_and_full_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rd = Path(tmp)
            _write_valid_usage(rd, phases=1)
            # Mark telemetry present so full pass is reachable
            u = json.loads((rd / "usage.json").read_text(encoding="utf-8"))
            u["strata_telemetry_delta"] = {"prompt_tokens": 10}
            u["system_hardware_snapshot"] = {"gpu_name": "RTX 4070"}
            (rd / "usage.json").write_text(json.dumps(u), encoding="utf-8")
            html_p = rd / "realistic-3d-flower.html"
            html_p.write_text(VALID_HTML, encoding="utf-8")
            sha = hashlib.sha256(html_p.read_bytes()).hexdigest()
            (rd / "artifact_hashes.json").write_text(
                json.dumps({"artifacts": [{"file": "realistic-3d-flower.html", "sha256": sha}]}),
                encoding="utf-8",
            )
            (rd / "benchmark_evidence.json").write_text(
                json.dumps({"hardware_sampling": {"status": "available", "sample_count": 5}}),
                encoding="utf-8",
            )
            rep_ok = ba.validate_benchmark_run(run_dir=rd, expected_phases=1)
            self.assertEqual(rep_ok["validation_status"], "passed")
            self.assertEqual(rep_ok["missing_evidence"], [])
            # Tamper hash -> must fail
            (rd / "artifact_hashes.json").write_text(
                json.dumps({"artifacts": [{"file": "realistic-3d-flower.html", "sha256": "0" * 64}]}),
                encoding="utf-8",
            )
            rep_bad = ba.validate_benchmark_run(run_dir=rd, expected_phases=1)
            self.assertEqual(rep_bad["validation_status"], "failed")
            self.assertTrue(any("SHA-256 mismatch" in f for f in rep_bad["checks_failed"]))
    def test_bad_importmap_non_completed_phase_and_missing_cited_file_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rd = Path(tmp)
            _write_valid_usage(rd, phases=2, all_completed=False)
            bad_html = "<!DOCTYPE html><html><head><script type='importmap'>{bad json</script></head><body></body></html>"
            (rd / "realistic-3d-flower.html").write_text(bad_html, encoding="utf-8")
            rep = ba.validate_benchmark_run(run_dir=rd, expected_phases=2, cited_files=["test_bundle.py"])
            self.assertEqual(rep["validation_status"], "failed")
            joined = "\n".join(rep["checks_failed"])
            self.assertIn("importmap", joined)
            self.assertIn("Non-completed phases", joined)
            self.assertIn("test_bundle.py", joined)
    def test_optional_js_syntax_check_missing_node_is_missing_evidence_not_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            html_p = Path(tmp) / "realistic-3d-flower.html"
            html_p.write_text(VALID_HTML, encoding="utf-8")
            with patch("lapo.benchmark_artifacts.shutil.which", return_value=None):
                rep = ba.validate_benchmark_run(html_file=html_p, skip_usage=True, check_js_syntax=True)
            self.assertEqual(rep["validation_status"], "passed_with_missing_evidence")
            self.assertEqual(rep["html_artifact"]["js_syntax_check"]["status"], "missing_evidence")
            self.assertEqual(rep["html_artifact"]["js_syntax_check"]["check_type"], "js_syntax_check_only")
    def test_published_v147_benchmark_runs_validate_cleanly_with_honest_missing_evidence(self) -> None:
        repo_root = Path(__file__).resolve().parent.parent
        for sub in ("run_b_loop2step", "run_c_dflash2"):
            rd = repo_root / "examples" / "qwen4-strata-benchmark" / sub
            if not rd.is_dir():
                self.skipTest(f"{rd} not present")
            rep = ba.validate_benchmark_run(run_dir=rd, expected_phases=9)
            self.assertEqual(rep["checks_failed"], [], f"Unexpected failures in {sub}: {rep['checks_failed']}")
            self.assertEqual(rep["validation_status"], "passed_with_missing_evidence")
            self.assertFalse(rep["html_artifact"]["offline_self_contained"])
if __name__ == "__main__":
    unittest.main()
