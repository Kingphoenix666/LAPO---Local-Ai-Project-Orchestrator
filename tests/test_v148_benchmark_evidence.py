"""Offline unit tests for v1.4.8 Workstream C (lapo.benchmark_capture)."""
from __future__ import annotations
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from lapo import benchmark_capture as bc
class TestV148BenchmarkEvidence(unittest.TestCase):
    def test_parse_nvidia_smi_csv_multi_gpu_and_na_values(self) -> None:
        sample_csv = (
            "0, NVIDIA GeForce RTX 4070, 566.36, 61, 148.50, 92, 9100, 12288\n"
            "1, NVIDIA GeForce RTX 3060, 566.36, 48, [N/A], 15, 1024, 12288\n"
        )
        rows = bc.parse_nvidia_smi_csv(sample_csv, sampled_at="2026-12-10T10:00:00+00:00")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["gpu_index"], 0)
        self.assertEqual(rows[0]["gpu_name"], "NVIDIA GeForce RTX 4070")
        self.assertEqual(rows[0]["temperature_c"], 61.0)
        self.assertEqual(rows[0]["power_draw_w"], 148.5)
        self.assertEqual(rows[1]["gpu_index"], 1)
        self.assertIsNone(rows[1]["power_draw_w"])
        summary = bc.summarize_hardware_samples(rows, interval_seconds=1.0)
        self.assertEqual(summary["status"], "available")
        self.assertEqual(len(summary["gpus"]), 2)
        self.assertEqual(summary["max_sampled_gpu_temp_c"], 61.0)
        self.assertEqual(summary["max_sampled_gpu_power_w"], 148.5)
        self.assertIn("sampled", summary["note"].lower())
    def test_nvidia_smi_missing_records_unavailable_cleanly(self) -> None:
        with patch("lapo.benchmark_capture.shutil.which", return_value=None):
            rows, err = bc.sample_nvidia_smi()
        self.assertEqual(rows, [])
        self.assertEqual(err, "nvidia_smi_not_found")
        summary = bc.summarize_hardware_samples(rows, interval_seconds=1.0, unavailable_reason=err)
        self.assertEqual(summary["status"], "unavailable")
        self.assertEqual(summary["reason"], "nvidia_smi_not_found")
        self.assertIsNone(summary["max_sampled_gpu_temp_c"])
        self.assertIsNone(summary["max_sampled_gpu_power_w"])
    def test_strata_metadata_parsing_and_no_config_path_leak(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_file = Path(tmp) / "secret_dir_name" / "model_cfg.json"
            cfg_file.parent.mkdir(parents=True)
            cfg_file.write_text(
                json.dumps(
                    {
                        "model_name": "qwen4-35b-a3b-gsq-rco-iq3_xxs",
                        "arch": "qwen4exp_q4_lite",
                        "effort": "high",
                        "qwen4_mtp_mode": "auto",
                        "api_key": "DO_NOT_LEAK_KEY",
                        "weights_path": "C:/Users/Private/weights.gguf",
                    }
                ),
                encoding="utf-8",
            )
            inspect_stdout = (
                "Model: qwen4-35b-a3b-gsq-rco-iq3_xxs\n"
                "Architecture: qwen4exp_q4_lite\n"
                "Source: strata_pack\n"
                f"Config: {cfg_file}\n"
            )
            parsed = bc.parse_strata_model_inspect_output(inspect_stdout, "qwen4-35b-a3b-gsq-rco-iq3_xxs")
            blob = json.dumps(parsed)
            self.assertEqual(parsed["arch"], "qwen4exp_q4_lite")
            self.assertEqual(parsed["model_source"], "strata_pack")
            self.assertEqual(parsed["qwen4_mtp_mode"], "auto")
            for forbidden in ("secret_dir_name", "model_cfg.json", "DO_NOT_LEAK_KEY", "weights.gguf"):
                self.assertNotIn(forbidden, blob)
        ver = bc.parse_strata_version_output("strata 0.2.29 (build 0.1.78)")
        self.assertEqual(ver, {"app": "0.2.29", "control": "0.1.78"})
        eng = bc.parse_strata_engines_output("Engines on this computer:\nq4_lite\n  0.1.77 cuda (in use)\n")
        self.assertEqual(eng["q4_lite"]["version"], "0.1.77")
        self.assertTrue(eng["q4_lite"]["in_use"])
        self.assertEqual(bc.parse_strata_engines_output("garbage output"), {})
    def test_capture_session_ctrl_c_and_sanitized_usage_join(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "evidence"
            artifact = Path(tmp) / "realistic-3d-flower.html"
            artifact.write_text("<!DOCTYPE html><html><head></head><body>ok</body></html>", encoding="utf-8")
            usage_p = Path(tmp) / "usage.json"
            usage_p.write_text(
                json.dumps(
                    {
                        "active_model": "qwen4-35b-a3b-gsq-rco-iq3_xxs",
                        "api_base_url": "http://127.0.0.1:47831/v1?secret=LEAK_URL",
                        "workspace_dir": "C:/Users/Private/Work",
                        "started_at": "2026-12-10T06:00:00+00:00",
                        "ended_at": "2026-12-10T07:00:00+00:00",
                        "elapsed_seconds": 3600.0,
                        "prompt_tokens": 1000,
                        "completion_tokens": 500,
                        "request_count": 10,
                        "tool_call_count": 12,
                        "retry_count": 0,
                        "error_count": 0,
                        "compaction_count": 0,
                        "strata_metrics_fetch": {"status": "unavailable", "reason": "html_proxy_response"},
                        "phase_engine_telemetry": [
                            {"phase_id": 1, "phase_name": "P1", "phase_status": "completed", "telemetry_status": "unavailable"}
                        ],
                    }
                ),
                encoding="utf-8",
            )
            sample_row = [
                {
                    "timestamp": "2026-12-10T06:01:00+00:00",
                    "gpu_index": 0,
                    "gpu_name": "RTX 4070",
                    "driver_version": "566.36",
                    "temperature_c": 62.0,
                    "power_draw_w": 150.0,
                    "utilization_pct": 88.0,
                    "vram_used_mib": 9000.0,
                    "vram_total_mib": 12288.0,
                }
            ]
            with patch("lapo.benchmark_capture.sample_nvidia_smi", return_value=(sample_row, None)), \
                 patch("lapo.benchmark_capture.time.sleep", side_effect=KeyboardInterrupt), \
                 patch("lapo.benchmark_capture.capture_strata_metadata", return_value={"status": "unavailable", "reason": "strata_cli_not_found", "versions": {"app": None, "control": None}, "engines": {}, "selected_model": None}):
                manifest = bc.run_capture_session(
                    output_dir=out_dir,
                    label="run_c_dflash2",
                    model_id="qwen4-35b-a3b-gsq-rco-iq3_xxs",
                    declared_loop_mode="off",
                    declared_drafting_mode="dflash2",
                    interval_seconds=1.0,
                    usage_json_path=usage_p,
                    artifact_paths=[artifact],
                )
            self.assertTrue((out_dir / "benchmark_evidence.json").is_file())
            self.assertTrue((out_dir / "hardware_samples.jsonl").is_file())
            self.assertTrue((out_dir / "strata_before.json").is_file())
            self.assertTrue((out_dir / "strata_after.json").is_file())
            self.assertTrue((out_dir / "artifact_hashes.json").is_file())
            # Declared mode stays strictly separate from observed mode
            self.assertEqual(manifest["operator_declared_mode"]["drafting_mode"], "dflash2")
            self.assertIsNone(manifest["observed_runtime_mode"])
            self.assertEqual(manifest["observation_status"], "unavailable")
            manifest_text = (out_dir / "benchmark_evidence.json").read_text(encoding="utf-8")
            for secret in ("LEAK_URL", "C:/Users/Private", "api_base_url", "workspace_dir"):
                self.assertNotIn(secret, manifest_text)
    def test_subprocess_calls_enforce_shell_false_and_timeout(self) -> None:
        calls = []
        def fake_run(cmd, **kwargs):
            calls.append((cmd, kwargs))
            return subprocess.CompletedProcess(cmd, 0, stdout="0, GPU, 566.0, 50, 100, 50, 4000, 12000\n", stderr="")
        with patch("lapo.benchmark_capture.shutil.which", return_value="/usr/bin/nvidia-smi"), \
             patch("lapo.benchmark_capture.subprocess.run", side_effect=fake_run):
            bc.sample_nvidia_smi(timeout_s=4.0)
            bc._run_readonly_cmd(["strata", "--version"], timeout_s=5.0)
        self.assertEqual(len(calls), 2)
        for cmd, kw in calls:
            self.assertIsInstance(cmd, list)
            self.assertIs(kw.get("shell"), False)
            self.assertIsNotNone(kw.get("timeout"))
if __name__ == "__main__":
    unittest.main()
