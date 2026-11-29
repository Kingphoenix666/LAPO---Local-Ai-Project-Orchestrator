"""Unit tests for StrataAdapter: discovery, UTF-8 SSE streaming, retries, tokenize, unload."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lapo.adapters.strata_adapter import (
    ENGINE_FAULT,
    ENGINE_READY,
    ENGINE_RESTARTING,
    ENGINE_TERMINATED,
    StrataAdapter,
    is_loopback_url,
)
from lapo.config import RuntimeConfig
from lapo.models import ModelAvailability
from tests.mock_strata_server import MockStrataServer


class TestStrataAdapter(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_loopback_detection(self) -> None:
        self.assertTrue(is_loopback_url("http://127.0.0.1:47831/v1"))
        self.assertTrue(is_loopback_url("http://localhost:5678/v1"))
        self.assertFalse(is_loopback_url("http://192.168.1.10:8080/v1"))

    def test_discover_models_distinguishes_active_installed_and_api_only(self) -> None:
        with MockStrataServer(model_id="active-model", n_ctx=32768) as srv:
            cfg = RuntimeConfig(workspace_dir=self.ws, api_base_url=srv.base_url, model_name="active-model")
            adapter = StrataAdapter(cfg)

            fake_installed = {
                "active-model": {"id": "active-model", "context_length": 32768},
                "dormant-model": {"id": "dormant-model", "context_length": 16384},
            }
            with patch.object(adapter, "_query_strata_cli_installed_models", return_value=fake_installed):
                models, err = adapter.discover_models()

            self.assertIsNone(err)
            by_id = {m.id: m for m in models}
            self.assertEqual(by_id["active-model"].availability, ModelAvailability.ACTIVE)
            self.assertEqual(by_id["dormant-model"].availability, ModelAvailability.INSTALLED_NOT_LOADED)

            # Without CLI inventory, API model is tagged API_ONLY
            with patch.object(adapter, "_query_strata_cli_installed_models", return_value={}):
                models2, _ = adapter.discover_models()
            self.assertEqual(models2[0].availability, ModelAvailability.API_ONLY)

    def test_sse_utf8_reasoning_content_and_fragmented_tool_calls(self) -> None:
        with MockStrataServer(model_id="utf8-model", n_ctx=16384) as srv:
            srv.queue_reply(
                {
                    "reasoning_content": "بررسی دقیق — step 1",
                    "content": "خروجی نهایی — آماده است",
                    "tool_calls": [
                        {
                            "id": "call_abc",
                            "type": "function",
                            "function": {
                                "name": "read_file",
                                "arguments": json.dumps({"path": "src/app.py"}),
                            },
                        }
                    ],
                    "usage": {"prompt_tokens": 200, "completion_tokens": 50},
                }
            )
            cfg = RuntimeConfig(workspace_dir=self.ws, api_base_url=srv.base_url, model_name="utf8-model")
            adapter = StrataAdapter(cfg)
            res = adapter.chat_completion(
                messages=[{"role": "user", "content": "hi"}],
                max_tokens=512,
                stream=True,
            )

            self.assertEqual(res.message["reasoning_content"], "بررسی دقیق — step 1")
            self.assertEqual(res.message["content"], "خروجی نهایی — آماده است")
            self.assertEqual(len(res.message["tool_calls"]), 1)
            tc = res.message["tool_calls"][0]
            self.assertEqual(tc["function"]["name"], "read_file")
            self.assertEqual(json.loads(tc["function"]["arguments"]), {"path": "src/app.py"})

    def test_post_tokenize_exact_and_fallback_estimate(self) -> None:
        with MockStrataServer(enable_tokenize=True) as srv:
            cfg = RuntimeConfig(workspace_dir=self.ws, api_base_url=srv.base_url)
            adapter = StrataAdapter(cfg)
            count, is_exact = adapter.count_tokens("hello world " * 20)
            self.assertTrue(is_exact)
            self.assertGreater(count, 32)
            self.assertEqual(len(srv.recorded_tokenize_requests), 1)

        with MockStrataServer(enable_tokenize=False) as srv:
            cfg = RuntimeConfig(workspace_dir=self.ws, api_base_url=srv.base_url)
            adapter = StrataAdapter(cfg)
            count, is_exact = adapter.count_tokens("hello world " * 20)
            self.assertFalse(is_exact)
            self.assertGreater(count, 100)

    def test_retry_recovers_after_transient_http_error(self) -> None:
        with MockStrataServer() as srv:
            srv.queue_reply({"http_error": 503, "error_msg": "loading experts"})
            srv.queue_reply({"content": "recovered ok", "non_stream": True})

            cfg = RuntimeConfig(
                workspace_dir=self.ws,
                api_base_url=srv.base_url,
                model_name=srv.model_id,
                max_api_retries=3,
                retry_backoff_s=0,
            )
            adapter = StrataAdapter(cfg)
            res = adapter.chat_completion(messages=[{"role": "user", "content": "ping"}], max_tokens=64, stream=False)
            self.assertEqual(res.message["content"], "recovered ok")
            self.assertEqual(res.retries_used, 1)

    def test_unload_verification(self) -> None:
        with MockStrataServer(unload_succeeds=True) as srv:
            cfg = RuntimeConfig(workspace_dir=self.ws, api_base_url=srv.base_url, model_name=srv.model_id)
            ok, msg = StrataAdapter(cfg).unload_model()
            self.assertTrue(ok)
            self.assertIn("unloaded", msg.lower())

        with MockStrataServer(unload_succeeds=False) as srv:
            cfg = RuntimeConfig(workspace_dir=self.ws, api_base_url=srv.base_url, model_name=srv.model_id)
            adapter = StrataAdapter(cfg)
            with patch("lapo.adapters.strata_adapter._resolve_cli_binary", return_value=None):
                ok, _ = adapter.unload_model()
            self.assertFalse(ok)


    def test_engine_fault_separated_from_terminated_and_oom(self) -> None:
        st_fault, detail_fault = StrataAdapter._classify_engine_state(
            {"loaded": False, "engine_error": "Engine fault: Access Violation 0xC0000005"},
            reachable=True,
        )
        self.assertEqual(st_fault, ENGINE_FAULT)
        self.assertIn("0xC0000005", detail_fault or "")

        st_term, _ = StrataAdapter._classify_engine_state(
            {"loaded": False, "error": "Engine terminated after restart limit"},
            reachable=True,
        )
        self.assertEqual(st_term, ENGINE_TERMINATED)

        st_restart, _ = StrataAdapter._classify_engine_state(
            {"state": "restarting", "loaded": False},
            reachable=True,
        )
        self.assertEqual(st_restart, ENGINE_RESTARTING)

        st_ready, _ = StrataAdapter._classify_engine_state({"loaded": True, "service": "strata"}, reachable=True)
        self.assertEqual(st_ready, ENGINE_READY)

    def test_inspect_server_separates_component_versions_and_context_dict(self) -> None:
        with MockStrataServer(model_id="qwen-gyro", n_ctx=0) as srv:
            srv.status_payload = {
                "service": "strata",
                "loaded": True,
                "engine": "0.1.64",
                "context": {"native": 524288, "max_positions": 524288},
            }
            cfg = RuntimeConfig(workspace_dir=self.ws, api_base_url=srv.base_url, model_name="qwen-gyro")
            adapter = StrataAdapter(cfg)
            with patch.object(
                adapter,
                "_query_strata_cli_versions",
                return_value={"app": "0.2.23", "control": "0.1.70"},
            ):
                insp = adapter.inspect_server()

            self.assertTrue(insp.reachable)
            self.assertEqual(insp.detected_context_tokens, 524288)
            self.assertEqual(insp.engine_version, "0.1.64")
            self.assertEqual(insp.component_versions["app"], "0.2.23")
            self.assertEqual(insp.component_versions["control"], "0.1.70")
            self.assertEqual(insp.component_versions["engine"], "0.1.64")

    def test_strata_0223_telemetry_expert_tier_delta_vs_gauge(self) -> None:
        from lapo.core.usage_ledger import UsageLedger

        cfg = RuntimeConfig(workspace_dir=self.ws, model_name="qwen-gyro")
        cfg.ensure_orchestrator_dirs()
        ledger = UsageLedger(cfg)
        start_snap = {
            "totals": {
                "since": 1000.0,
                "requests": 1,
                "prompt_tokens": 1000,
                "reused": 200,
                "output_tokens": 100,
                "decode_ms": 2000.0,
                "drafts_offered": 50,
                "drafts_accepted": 30,
                "ram_blobs": 10,
                "file_blobs": 5,
                "file_mb": 12.5,
                "hit_rate": 0.72,
                "pcie_share": 0.25,
            }
        }
        end_snap = {
            "engine": {"expert_slots": 2801, "experts": 24576, "expert_cache_mib": 3487, "drafting": "dflash2", "kv": "int8"},
            "totals": {
                "since": 1000.0,
                "requests": 3,
                "prompt_tokens": 3000,
                "reused": 1200,
                "output_tokens": 600,
                "decode_ms": 12000.0,
                "drafts_offered": 150,
                "drafts_accepted": 105,
                "ram_blobs": 40,
                "file_blobs": 15,
                "file_mb": 42.5,
                "hit_rate": 0.81,
                "pcie_share": 0.22,
            },
            "hardware": {"gpu_util": 55, "gpu_mem_used": 12000000000, "ram_used": 28000000000},
            "hardware_static": {"gpu_name": "NVIDIA GeForce RTX 4070", "cpu_name": "i5-13600K"},
        }
        ledger.mark_started(
            detected_ctx=524288,
            engine_version="0.1.64",
            strata_metrics_snapshot=start_snap,
            component_versions={"app": "0.2.23", "control": "0.1.70", "engine": "0.1.64"},
        )
        ledger.record_strata_metrics_end(end_snap)

        et = ledger.data["strata_expert_tier"]
        self.assertEqual(et["ram_blobs_delta"], 30)
        self.assertEqual(et["file_blobs_delta"], 10)
        self.assertEqual(et["file_mb_delta"], 30.0)
        # Gauges MUST NOT be subtracted like counters
        self.assertEqual(et["hit_rate"], 0.81)
        self.assertEqual(et["pcie_share"], 0.22)
        self.assertEqual(et["drafting"], "dflash2")
        self.assertEqual(ledger.data["system_hardware_snapshot"]["gpu_name"], "NVIDIA GeForce RTX 4070")


if __name__ == "__main__":
    unittest.main()