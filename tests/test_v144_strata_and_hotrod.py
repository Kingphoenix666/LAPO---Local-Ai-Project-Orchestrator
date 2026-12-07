"""Comprehensive offline regression tests for LAPO v1.4.4:
Strata capability inspection, Qwen4 readiness, reasoning policy, HotRod looper.v2 metrics,
per-phase telemetry, read-only `strata scan`, LAPO Execution Profiles, and GUI/CLI round-trips.
"""
from __future__ import annotations
import io
import json
import subprocess
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from lapo.adapters.strata_adapter import (
    VISION_UNKNOWN,
    StrataAdapter,
)
from lapo.adapters.strata_capabilities import (
    normalize_strata_metrics,
    parse_strata_scan_output,
)
from lapo.cli import build_parser, main as cli_main
from lapo.config import (
    LAPO_EXECUTION_PROFILES,
    LAPO_PROFILE_HELP_TEXT,
    STRATA_HOTROD_PROFILES,
    RuntimeConfig,
    UserSettings,
)
from lapo.core.orchestrator import ProjectOrchestrator
from lapo.core.usage_ledger import UsageLedger
from lapo.events import EventBus, EventType
from lapo.models import (
    CAPABILITY_SUPPORTED,
    CAPABILITY_UNKNOWN,
    CAPABILITY_UNSUPPORTED,
    CLI_UNAVAILABLE,
    PhaseDefinition,
    PhasePlan,
    normalize_reasoning_budget_tokens,
    normalize_reasoning_effort,
    resolve_reasoning_policy,
)
from lapo.ui.phase_editor import PhaseEditor
from lapo.ui.settings_dialog import SettingsDialog, _parse_optional_budget_input
from lapo.ui.theme_manager import ThemeManager
from lapo.ui.window_config_helpers import (
    apply_config_dict_to_state,
    build_runtime_config,
    default_project_settings_state,
)
def _mock_json_post_response(payload_dict: dict, status_code: int = 200) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    raw = json.dumps(payload_dict).encode("utf-8")
    resp.content = raw
    resp.json.return_value = payload_dict
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp
class TestV144CapabilitiesAndQwen4(unittest.TestCase):
    """STR-01, STR-02, STR-03 capability-driven inspection and Qwen4 readiness."""
    def test_exact_model_matching_no_first_model_capability_leak(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = RuntimeConfig(workspace_dir=Path(tmp), model_name="unrelated-model")
            adapter = StrataAdapter(cfg)
            api_models = {
                "qwen4-35b-a3b": {
                    "id": "qwen4-35b-a3b",
                    "engine_family": "qwen4",
                    "model_source": "strata_pack",
                    "backend": "cuda",
                    "capabilities": {"vision": True, "loop": True, "reasoning_effort": True},
                },
                "unrelated-model": {"id": "unrelated-model"},
            }
            with patch.object(adapter, "_safe_get_json", return_value=None), \
                 patch.object(adapter, "_query_api_models", return_value=(True, api_models, None)), \
                 patch.object(adapter, "count_tokens", return_value=(5, False)), \
                 patch.object(adapter, "_query_strata_cli_versions", return_value={"app": None, "control": None}), \
                 patch("lapo.adapters.strata_adapter._resolve_cli_binary", return_value=None):
                insp = adapter.inspect_server()
            self.assertTrue(insp.reachable)
            self.assertTrue(insp.api_ready)
            self.assertEqual(insp.capabilities.model_id, "unrelated-model")
            self.assertEqual(insp.capabilities.engine_family, "unknown")
            self.assertEqual(insp.capabilities.model_source, "unknown")
            self.assertEqual(insp.capabilities.get_capability("vision"), CAPABILITY_UNKNOWN)
            self.assertEqual(insp.capabilities.get_capability("loop"), CAPABILITY_UNKNOWN)
            self.assertEqual(insp.capabilities.get_capability("reasoning_effort"), CAPABILITY_UNKNOWN)
            self.assertEqual(insp.vision_capability, VISION_UNKNOWN)
    def test_qwen4_authoritative_metadata_component_versions_and_live_context(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = RuntimeConfig(workspace_dir=Path(tmp), model_name="qwen4-35b-a3b-unsloth")
            adapter = StrataAdapter(cfg)
            def fake_get(url: str, timeout: float = 8.0):
                if url.endswith("/status"):
                    return {
                        "engine": "0.1.75.1",
                        "engine_family": "strata-q4-lite",
                        "service": "strata-serve",
                        "backend": "cuda",
                        "cache_max_tokens": 131072,
                        "loaded": True,
                    }
                return None
            api_models = {
                "qwen4-35b-a3b-unsloth": {
                    "id": "qwen4-35b-a3b-unsloth",
                    "model_source": "unsloth-gguf",
                    "supported_parameters": ["reasoning_effort", "reasoning_budget_tokens"],
                    "capabilities": {"drafting": True},
                }
            }
            with patch.object(adapter, "_safe_get_json", side_effect=fake_get), \
                 patch.object(adapter, "_query_api_models", return_value=(True, api_models, None)), \
                 patch.object(adapter, "count_tokens", return_value=(12, True)), \
                 patch.object(adapter, "_query_strata_cli_versions", return_value={"app": "0.2.28", "control": "0.1.75.2"}), \
                 patch("lapo.adapters.strata_adapter._resolve_cli_binary", return_value="/usr/bin/strata"):
                insp = adapter.inspect_server()
            self.assertTrue(insp.api_ready)
            self.assertEqual(insp.detected_context_tokens, 131072)
            self.assertEqual(insp.component_versions["app"], "0.2.28")
            self.assertEqual(insp.component_versions["control"], "0.1.75.2")
            self.assertEqual(insp.component_versions["engine"], "0.1.75.1")
            self.assertEqual(insp.component_versions["service"], "strata-serve")
            self.assertEqual(insp.capabilities.engine_family, "qwen4")
            self.assertEqual(insp.capabilities.model_source, "gguf")
            self.assertEqual(insp.capabilities.backend, "cuda")
            self.assertEqual(insp.capabilities.get_capability("reasoning_effort"), CAPABILITY_SUPPORTED)
            self.assertEqual(insp.capabilities.get_capability("reasoning_budget"), CAPABILITY_SUPPORTED)
            self.assertEqual(insp.capabilities.get_capability("drafting"), CAPABILITY_SUPPORTED)
            self.assertEqual(insp.capabilities.get_capability("loop"), CAPABILITY_UNKNOWN)
            self.assertEqual(insp.capabilities.get_capability("vision"), CAPABILITY_UNKNOWN)
            self.assertIn("reasoning_effort", insp.capabilities.capability_sources)
    def test_qwen4_without_api_endpoint_reported_not_ready_without_relaunch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = RuntimeConfig(workspace_dir=Path(tmp), model_name="qwen4-35b-a3b")
            adapter = StrataAdapter(cfg)
            def fake_get(url: str, timeout: float = 8.0):
                if url.endswith("/status"):
                    return {"engine": "strata-q4-lite", "loaded": True, "openai_api": False}
                return None
            with patch.object(adapter, "_safe_get_json", side_effect=fake_get), \
                 patch.object(adapter, "_query_api_models", return_value=(False, {}, "404 Not Found")), \
                 patch.object(adapter, "count_tokens", return_value=(4, False)), \
                 patch.object(adapter, "_query_strata_cli_versions", return_value={"app": None, "control": None}), \
                 patch("lapo.adapters.strata_adapter._resolve_cli_binary", return_value=None), \
                 patch("lapo.adapters.strata_adapter.subprocess.run") as mock_sub:
                insp = adapter.inspect_server()
            self.assertFalse(insp.api_ready)
            self.assertEqual(insp.capabilities.get_capability("chat_completions"), CAPABILITY_UNSUPPORTED)
            self.assertIsNotNone(insp.error)
            self.assertIn("API endpoint unavailable", insp.error or "")
            mock_sub.assert_not_called()
    def test_independent_endpoint_failures_tolerated(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = RuntimeConfig(workspace_dir=Path(tmp), model_name="generic-model")
            adapter = StrataAdapter(cfg)
            with patch.object(adapter, "_safe_get_json", return_value=None), \
                 patch.object(adapter, "_query_api_models", return_value=(True, {"generic-model": {"id": "generic-model"}}, None)), \
                 patch.object(adapter, "count_tokens", return_value=(3, False)), \
                 patch.object(adapter, "_query_strata_cli_versions", return_value={"app": None, "control": None}), \
                 patch("lapo.adapters.strata_adapter._resolve_cli_binary", return_value=None):
                insp = adapter.inspect_server()
            self.assertTrue(insp.reachable)
            self.assertTrue(insp.api_ready)
            self.assertEqual(insp.capabilities.get_capability("metrics_json"), CAPABILITY_UNSUPPORTED)
            self.assertEqual(insp.capabilities.get_capability("model_scan_cli"), CLI_UNAVAILABLE)
            self.assertEqual(insp.capabilities.get_capability("loop"), CAPABILITY_UNKNOWN)
class TestV144ReasoningPolicy(unittest.TestCase):
    """STR-04 & STR-05 validation, inheritance, capability gating, and backward compatibility."""
    def test_validation_and_zero_preservation(self) -> None:
        self.assertIsNone(normalize_reasoning_effort(None))
        self.assertIsNone(normalize_reasoning_effort(""))
        self.assertIsNone(normalize_reasoning_effort("inherit"))
        self.assertEqual(normalize_reasoning_effort("HIGH"), "high")
        self.assertEqual(normalize_reasoning_effort("xhigh"), "xhigh")
        for bad_eff in (True, False, 1, 2.5, "ultra", "max"):
            with self.assertRaises(ValueError):
                normalize_reasoning_effort(bad_eff)
        self.assertIsNone(normalize_reasoning_budget_tokens(None))
        self.assertEqual(normalize_reasoning_budget_tokens(0), 0)
        self.assertEqual(normalize_reasoning_budget_tokens(8192), 8192)
        for bad_bud in (True, False, -1, 1.5, "100", "0"):
            with self.assertRaises(ValueError):
                normalize_reasoning_budget_tokens(bad_bud)
        with tempfile.TemporaryDirectory() as tmp:
            cfg = RuntimeConfig(workspace_dir=Path(tmp), reasoning_effort="inherit", reasoning_budget_tokens=0)
            self.assertIsNone(cfg.reasoning_effort)
            self.assertEqual(cfg.reasoning_budget_tokens, 0)
            self.assertEqual(cfg.to_safe_dict()["reasoning_budget_tokens"], 0)
            reloaded = RuntimeConfig.from_dict(cfg.to_safe_dict())
            self.assertIsNone(reloaded.reasoning_effort)
            self.assertEqual(reloaded.reasoning_budget_tokens, 0)
    def test_phase_override_and_legacy_phase_plan_compat(self) -> None:
        eff, bud = resolve_reasoning_policy(
            global_effort="high",
            global_budget_tokens=4096,
            phase_effort=None,
            phase_budget_tokens=0,
        )
        self.assertEqual(eff, "high")
        self.assertEqual(bud, 0)
        legacy = PhaseDefinition.from_dict({"id": 1, "name": "Legacy", "prompt": "Build it"})
        self.assertIsNone(legacy.reasoning_effort)
        self.assertIsNone(legacy.reasoning_budget_tokens)
        plan = PhasePlan(
            plan_id="plan-1",
            workspace="/tmp/ws",
            phases=[
                legacy,
                PhaseDefinition(id=2, name="Audit", prompt="Check", reasoning_effort="high", reasoning_budget_tokens=0),
            ],
            active_phase_id=1,
        )
        restored = PhasePlan.from_manifest_dict(plan.to_manifest_dict())
        self.assertIsNone(restored.phases[0].reasoning_effort)
        self.assertEqual(restored.phases[1].reasoning_effort, "high")
        self.assertEqual(restored.phases[1].reasoning_budget_tokens, 0)
    def test_payload_unset_vs_supported_vs_unsupported_no_retry_loop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bus = EventBus()
            events = []
            bus.subscribe(lambda ev: events.append(ev))
            cfg = RuntimeConfig(workspace_dir=Path(tmp), model_name="qwen4-35b-a3b", max_api_retries=5)
            adapter = StrataAdapter(cfg, event_bus=bus)
            ok_body = {
                "choices": [{"message": {"role": "assistant", "content": "OK"}, "finish_reason": "stop"}],
                "usage": {
                    "prompt_tokens": 20,
                    "completion_tokens": 15,
                    "completion_tokens_details": {"reasoning_tokens": 7},
                },
            }
            captured = []
            def fake_post(url, headers=None, proxies=None, json=None, stream=False, timeout=None):
                captured.append(dict(json or {}))
                return _mock_json_post_response(ok_body)
            # 1) Unset / inherit: payload omits both keys
            with patch("lapo.adapters.strata_adapter.requests.post", side_effect=fake_post):
                adapter.chat_completion(
                    messages=[{"role": "user", "content": "hi"}],
                    max_tokens=128,
                    stream=False,
                    reasoning_effort="inherit",
                    reasoning_budget_tokens=None,
                )
            self.assertEqual(len(captured), 1)
            self.assertNotIn("reasoning_effort", captured[0])
            self.assertNotIn("reasoning_budget_tokens", captured[0])
            # 2) Unknown/unsupported: omits keys with warning, single request (no retry loop)
            captured.clear()
            events.clear()
            adapter.capabilities.set_capability("reasoning_effort", CAPABILITY_UNSUPPORTED, "/props")
            adapter.capabilities.set_capability("reasoning_budget", CAPABILITY_UNKNOWN, None)
            with patch("lapo.adapters.strata_adapter.requests.post", side_effect=fake_post):
                adapter.chat_completion(
                    messages=[{"role": "user", "content": "hi"}],
                    max_tokens=128,
                    stream=False,
                    reasoning_effort="high",
                    reasoning_budget_tokens=2048,
                )
            self.assertEqual(len(captured), 1)
            self.assertNotIn("reasoning_effort", captured[0])
            self.assertNotIn("reasoning_budget_tokens", captured[0])
            warn_msgs = [e.message for e in events if e.type == EventType.LOG and e.level == "warning"]
            self.assertTrue(any("reasoning_effort" in m for m in warn_msgs))
            self.assertTrue(any("reasoning_budget_tokens" in m for m in warn_msgs))
            # 3) Positively supported: sends effort once and preserves explicit 0 budget
            captured.clear()
            adapter.capabilities.set_capability("reasoning_effort", CAPABILITY_SUPPORTED, "/v1/models")
            adapter.capabilities.set_capability("reasoning_budget", CAPABILITY_SUPPORTED, "/v1/models")
            with patch("lapo.adapters.strata_adapter.requests.post", side_effect=fake_post):
                res = adapter.chat_completion(
                    messages=[{"role": "user", "content": "hi"}],
                    max_tokens=128,
                    stream=False,
                    reasoning_effort="high",
                    reasoning_budget_tokens=0,
                )
            self.assertEqual(len(captured), 1)
            self.assertEqual(captured[0]["reasoning_effort"], "high")
            self.assertEqual(captured[0]["reasoning_budget_tokens"], 0)
            self.assertEqual(res.usage["completion_tokens_details"]["reasoning_tokens"], 7)
    def test_orchestrator_central_call_resolves_active_phase_policy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = RuntimeConfig(
                workspace_dir=Path(tmp),
                model_name="qwen4-35b-a3b",
                reasoning_effort="low",
                reasoning_budget_tokens=1024,
            )
            orch = ProjectOrchestrator(cfg)
            fake_insp = SimpleNamespace(
                reachable=True,
                detected_context_tokens=131072,
                active_model_ids=["qwen4-35b-a3b"],
                engine_version="0.1.75.1",
                engine_state="READY",
                error=None,
                vision_capability=VISION_UNKNOWN,
                vision_source=None,
                component_versions={"engine": "0.1.75.1"},
                capabilities=None,
            )
            seen_kwargs = []
            def fake_chat(**kwargs):
                seen_kwargs.append(dict(kwargs))
                return SimpleNamespace(
                    message={"role": "assistant", "content": "Done."},
                    finish_reason="stop",
                    usage={"prompt_tokens": 10, "completion_tokens": 5},
                    timings={},
                    elapsed_s=0.1,
                    retries_used=0,
                    was_stopped=False,
                    watchdog_triggered=False,
                    watchdog_reason=None,
                    vision_stripped_images=0,
                    vision_fallback_reason=None,
                )
            with patch.object(orch.adapter, "inspect_server", return_value=fake_insp), \
                 patch.object(orch.adapter, "fetch_strata_metrics", return_value=None), \
                 patch.object(orch.adapter, "count_tokens", return_value=(10, False)), \
                 patch.object(orch.adapter, "chat_completion", side_effect=fake_chat):
                orch.run(
                    [
                        {
                            "name": "Phase 1",
                            "prompt": "Finish",
                            "reasoning_effort": "high",
                            "reasoning_budget_tokens": 0,
                        }
                    ],
                    resume=False,
                    max_turns=1,
                )
            self.assertGreaterEqual(len(seen_kwargs), 1)
            self.assertEqual(seen_kwargs[0]["reasoning_effort"], "high")
            self.assertEqual(seen_kwargs[0]["reasoning_budget_tokens"], 0)
class TestV144HotRodMetricsAndTelemetry(unittest.TestCase):
    """HR-01..HR-06 metrics normalization, phase deltas, epoch reset, and privacy."""
    def test_hotrod_looper_v2_partial_and_prometheus_rejection(self) -> None:
        self.assertIsNone(normalize_strata_metrics("# HELP reqs total\nstrata_requests 5\n"))
        self.assertIsNone(normalize_strata_metrics(None))
        full_hotrod = {
            "engine": {
                "model": "qwen3.8-flash-next",
                "family": "hotrod_qwen",
                "version": "looper.v2",
                "max_context": 262144,
                "drafting": "mtp",
                "kv_type": "int8",
                "loop_enabled": False,
            },
            "totals": {
                "since": "2026-12-07T10:00:00Z",
                "requests": 12,
                "prompt_tokens": 50000,
                "prompt_tokens_reused": 25000,
                "output_tokens": 6000,
                "prompt_ms": 4000.0,
                "decode_ms": 200000.0,
                "drafts_offered": 1000,
                "drafts_accepted": 650,
                "file_read_mb": 128.5,
            },
            "live": {
                "state": "generating",
                "queued_requests": 0,
                "decode_tok_s": 31.2,
                "slots": [
                    {"id": 0, "state": "decoding", "prompt_tokens": 1200, "generated_tokens": 45, "tok_s": 31.2},
                    {"id": 1, "state": "idle", "prompt_tokens": 0, "generated_tokens": 0, "tok_s": 0.0},
                ],
            },
            "requests": [
                {
                    "duration_ms": 1450.0,
                    "hit_rate": 0.91,
                    "decode_tok_s": 30.5,
                    "prompt": "SECRET_USER_PROMPT_DO_NOT_STORE",
                    "output": "SECRET_MODEL_OUTPUT_DO_NOT_STORE",
                    "reasoning": "SECRET_CHAIN_OF_THOUGHT",
                    "authorization": "Bearer SUPER_SECRET_API_KEY",
                }
            ],
            "conversation_cache": {"enabled": True, "slots": 4, "parks": 3, "restores": 2, "reused_tokens": 18000},
            "hardware": {
                "gpus": [{"util_pct": 88.0, "mem_used_bytes": 10_000_000_000, "temp_c": 67.0}],
                "ram_used_bytes": 16_000_000_000,
            },
            "residency": {"age_ms": 420, "hit_rate": 0.92, "pcie_share": 0.11, "experts": list(range(500))},
            "timeline": {"windows": [{"read_wait_ms": 1.5} for _ in range(300)]},
        }
        norm = normalize_strata_metrics(full_hotrod)
        assert norm is not None
        serialized = json.dumps(norm)
        for secret in ("SECRET_USER_PROMPT", "SECRET_MODEL_OUTPUT", "SECRET_CHAIN_OF_THOUGHT", "SUPER_SECRET_API_KEY"):
            self.assertNotIn(secret, serialized)
        self.assertEqual(norm["live"]["slots_count"], 2)
        self.assertEqual(norm["live"]["active_slots"], 1)
        self.assertEqual(norm["residency_summary"]["row_count"], 500)
        self.assertNotIn("experts", norm["residency_summary"])
        self.assertEqual(norm["timeline_summary"]["window_count"], 300)
        self.assertNotIn("windows", norm["timeline_summary"])
        self.assertEqual(norm["request_summary"]["latest_hit_rate"], 0.91)
        partial = normalize_strata_metrics({"totals": {"since": "t0", "requests": 1, "prompt_tokens": 100}})
        assert partial is not None
        self.assertIn("hardware", partial["missing_groups"])
        self.assertIn("residency", partial["missing_groups"])
        self.assertIn("timeline", partial["missing_groups"])
        self.assertNotIn("output_tokens", partial["totals"])
        self.assertEqual(partial["hardware"], {})
    def test_phase_telemetry_deltas_epoch_reset_gauges_and_final_report_privacy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = RuntimeConfig(workspace_dir=Path(tmp), model_name="qwen4-35b-a3b")
            cfg.ensure_orchestrator_dirs()
            ledger = UsageLedger(cfg)
            snap_start = {
                "engine": {"family": "qwen4", "version": "0.1.75.1", "drafting": "mtp"},
                "totals": {
                    "since": "epoch-1",
                    "requests": 1,
                    "prompt_tokens": 1000,
                    "prompt_tokens_reused": 200,
                    "output_tokens": 100,
                    "decode_ms": 5000.0,
                    "drafts_offered": 100,
                    "drafts_accepted": 60,
                    "file_read_mb": 10.0,
                },
                "hardware": {"gpu_mem_used_bytes": 8_000_000_000, "ram_used_bytes": 12_000_000_000},
                "requests": [{"hit_rate": 0.70, "prompt": "NEVER_SAVE_THIS_PROMPT"}],
            }
            snap_p1_end = {
                "engine": {"family": "qwen4", "version": "0.1.75.1", "drafting": "mtp"},
                "totals": {
                    "since": "epoch-1",
                    "requests": 4,
                    "prompt_tokens": 5000,
                    "prompt_tokens_reused": 2200,
                    "output_tokens": 1100,
                    "decode_ms": 55000.0,
                    "drafts_offered": 600,
                    "drafts_accepted": 360,
                    "file_read_mb": 35.0,
                },
                "hardware": {"gpu_mem_used_bytes": 9_500_000_000, "ram_used_bytes": 14_000_000_000},
                "requests": [{"hit_rate": 0.88, "output": "NEVER_SAVE_THIS_OUTPUT"}],
                "residency": {"experts": list(range(200)), "hit_rate": 0.88},
                "timeline": {"windows": [{"read_wait_ms": 2.0} for _ in range(100)]},
            }
            snap_p2_reset = {
                "engine": {"family": "qwen4", "version": "0.1.75.1"},
                "totals": {
                    "since": "epoch-2",
                    "requests": 1,
                    "prompt_tokens": 300,
                    "output_tokens": 50,
                    "decode_ms": 2000.0,
                },
            }
            ledger.mark_started(detected_ctx=131072, engine_version="0.1.75.1", strata_metrics_snapshot=snap_start)
            ledger.begin_phase_telemetry(1, "Core", snap_start)
            p1 = ledger.end_phase_telemetry(1, "Core", "completed", snap_p1_end)
            self.assertFalse(p1["epoch_reset"])
            self.assertEqual(p1["prompt_tokens_delta"], 4000)
            self.assertEqual(p1["prompt_tokens_reused_delta"], 2000)
            self.assertEqual(p1["output_tokens_delta"], 1000)
            self.assertAlmostEqual(p1["weighted_decode_tok_s"], 20.0, places=2)
            self.assertAlmostEqual(p1["draft_accept_pct"], 60.0, places=2)
            self.assertAlmostEqual(p1["file_read_mb_delta"], 25.0, places=2)
            self.assertEqual(p1["gpu_mem_sample_bytes"], 9_500_000_000)
            self.assertEqual(p1["ram_sample_bytes"], 14_000_000_000)
            self.assertAlmostEqual(p1["latest_hit_rate"], 0.88, places=4)
            self.assertEqual(p1["telemetry_status"], "complete")
            ledger.begin_phase_telemetry(2, "ResetPhase", snap_p1_end)
            p2 = ledger.end_phase_telemetry(2, "ResetPhase", "completed", snap_p2_reset)
            self.assertTrue(p2["epoch_reset"])
            self.assertIsNone(p2["prompt_tokens_delta"])
            self.assertIsNone(p2["output_tokens_delta"])
            ledger.begin_phase_telemetry(3, "NoMetrics", None)
            p3 = ledger.end_phase_telemetry(3, "NoMetrics", "completed", None)
            self.assertEqual(p3["telemetry_status"], "unavailable")
            ledger.record_strata_metrics_end(snap_p1_end)
            plan = PhasePlan(
                plan_id="p-test",
                workspace=tmp,
                phases=[PhaseDefinition(id=1, name="Core", prompt="do")],
                active_phase_id=1,
            )
            json_path, md_path, report_obj, md_text = ledger.generate_final_reports(plan, [], [])
            for required_key in (
                "strata_telemetry",
                "expert_tier_activity",
                "conversation_cache",
                "system_resource_usage",
                "tokens",
                "phases",
                "files_created_or_modified",
                "locked_files",
                "live_requests",
                "known_blockers",
                "unverified_items",
                "runtime_capabilities",
                "phase_engine_telemetry",
                "inference_engine_summary",
            ):
                self.assertIn(required_key, report_obj)
            self.assertIn("## Inference Engine & Resource Summary", md_text)
            self.assertEqual(report_obj["inference_engine_summary"]["phases_tracked"], 3)
            self.assertEqual(report_obj["inference_engine_summary"]["phases_with_unavailable_telemetry"], 1)
            usage_text = cfg.usage_file.read_text(encoding="utf-8")
            report_text = json_path.read_text(encoding="utf-8")
            for blob in (usage_text, report_text):
                self.assertNotIn("NEVER_SAVE_THIS_PROMPT", blob)
                self.assertNotIn("NEVER_SAVE_THIS_OUTPUT", blob)
                self.assertNotIn('"windows":', blob)
                self.assertNotIn('"experts":', blob)

    def test_session_epoch_reset_marks_all_deltas_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = RuntimeConfig(workspace_dir=Path(tmp), model_name="qwen4-35b-a3b")
            cfg.ensure_orchestrator_dirs()
            ledger = UsageLedger(cfg)
            ledger.mark_started(
                detected_ctx=131072,
                strata_metrics_snapshot={
                    "totals": {
                        "since": "epoch-1",
                        "requests": 5,
                        "prompt_tokens": 2000,
                        "prompt_tokens_reused": 500,
                        "output_tokens": 400,
                        "decode_ms": 10000.0,
                        "drafts_offered": 100,
                        "drafts_accepted": 70,
                        "ram_blobs": 20,
                        "file_blobs": 5,
                        "file_read_mb": 50.0,
                    }
                },
            )
            ledger.record_strata_metrics_end(
                {
                    "totals": {
                        "since": "epoch-2",
                        "requests": 2,
                        "prompt_tokens": 600,
                        "prompt_tokens_reused": 100,
                        "output_tokens": 120,
                        "decode_ms": 3000.0,
                        "drafts_offered": 40,
                        "drafts_accepted": 25,
                        "ram_blobs": 4,
                        "file_blobs": 1,
                        "file_read_mb": 10.0,
                    },
                    "hardware": {"gpu_mem_used_bytes": 8_000_000_000},
                }
            )
            delta = ledger.data["strata_telemetry_delta"]
            self.assertEqual(delta["epoch_status"], "reset")
            self.assertTrue(delta["epoch_reset"])
            for k in (
                "prompt_tokens",
                "prompt_tokens_read",
                "prompt_tokens_reused",
                "prompt_reuse_pct",
                "output_tokens",
                "weighted_decode_tok_s",
                "drafts_offered",
                "drafts_accepted",
                "draft_accept_pct",
            ):
                self.assertIsNone(delta[k], f"Expected {k} to be None on epoch reset")
            et = ledger.data["strata_expert_tier"]
            self.assertIsNone(et["ram_blobs_delta"])
            self.assertIsNone(et["file_blobs_delta"])
            self.assertIsNone(et["file_mb_delta"])
            summary = ledger.build_inference_engine_summary()
            self.assertEqual(summary["availability"], "partial")
    def test_session_missing_epoch_marks_unknown_and_omits_deltas(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = RuntimeConfig(workspace_dir=Path(tmp), model_name="qwen4-35b-a3b")
            cfg.ensure_orchestrator_dirs()
            ledger = UsageLedger(cfg)
            ledger.mark_started(
                detected_ctx=131072,
                strata_metrics_snapshot={
                    "totals": {"requests": 1, "prompt_tokens": 500, "output_tokens": 100}
                },
            )
            ledger.record_strata_metrics_end(
                {
                    "totals": {"requests": 4, "prompt_tokens": 1500, "output_tokens": 350},
                    "hardware": {"gpu_mem_used_bytes": 9_000_000_000},
                }
            )
            delta = ledger.data["strata_telemetry_delta"]
            self.assertEqual(delta["epoch_status"], "unknown")
            self.assertFalse(delta["epoch_reset"])
            self.assertIsNone(delta["prompt_tokens"])
            self.assertIsNone(delta["output_tokens"])
            summary = ledger.build_inference_engine_summary()
            self.assertEqual(summary["availability"], "partial")
            self.assertTrue(any("epoch_status=unknown" in obs for obs in summary["observations"]))
            plan = PhasePlan(
                plan_id="p-unk",
                workspace=tmp,
                phases=[PhaseDefinition(id=1, name="P1", prompt="do")],
                active_phase_id=1,
            )
            _jp, _mp, _rep, md_text = ledger.generate_final_reports(plan, [], [])
            self.assertIn("epoch_status=unknown", md_text)
    def test_session_missing_counter_baseline_returns_none_not_end_value(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = RuntimeConfig(workspace_dir=Path(tmp), model_name="qwen4-35b-a3b")
            cfg.ensure_orchestrator_dirs()
            ledger = UsageLedger(cfg)
            ledger.mark_started(
                detected_ctx=131072,
                strata_metrics_snapshot={
                    "totals": {"since": "epoch-1", "requests": 1, "prompt_tokens": 1000}
                },
            )
            ledger.record_strata_metrics_end(
                {
                    "totals": {
                        "since": "epoch-1",
                        "requests": 3,
                        "prompt_tokens": 2500,
                        "output_tokens": 420,
                    }
                }
            )
            delta = ledger.data["strata_telemetry_delta"]
            self.assertEqual(delta["epoch_status"], "matched")
            self.assertEqual(delta["prompt_tokens"], 1500)
            self.assertIsNone(delta["output_tokens"])
    def test_session_partial_metrics_computes_present_and_keeps_missing_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = RuntimeConfig(workspace_dir=Path(tmp), model_name="qwen4-35b-a3b")
            cfg.ensure_orchestrator_dirs()
            ledger = UsageLedger(cfg)
            ledger.mark_started(
                detected_ctx=131072,
                strata_metrics_snapshot={
                    "totals": {
                        "since": "epoch-1",
                        "requests": 2,
                        "prompt_tokens": 1000,
                        "output_tokens": 200,
                    }
                },
            )
            ledger.record_strata_metrics_end(
                {
                    "totals": {
                        "since": "epoch-1",
                        "requests": 5,
                        "prompt_tokens": 3500,
                    },
                    "hardware": {"gpu_mem_used_bytes": 9_000_000_000},
                }
            )
            delta = ledger.data["strata_telemetry_delta"]
            self.assertEqual(delta["epoch_status"], "matched")
            self.assertEqual(delta["prompt_tokens"], 2500)
            self.assertIsNone(delta["output_tokens"])
            self.assertEqual(ledger.build_inference_engine_summary()["availability"], "partial")
    def test_session_legitimate_zero_counter_delta_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = RuntimeConfig(workspace_dir=Path(tmp), model_name="qwen4-35b-a3b")
            cfg.ensure_orchestrator_dirs()
            ledger = UsageLedger(cfg)
            ledger.mark_started(
                detected_ctx=131072,
                strata_metrics_snapshot={
                    "totals": {
                        "since": "epoch-1",
                        "requests": 0,
                        "prompt_tokens": 0,
                        "prompt_tokens_reused": 0,
                        "output_tokens": 0,
                        "file_read_mb": 0.0,
                    }
                },
            )
            ledger.record_strata_metrics_end(
                {
                    "totals": {
                        "since": "epoch-1",
                        "requests": 0,
                        "prompt_tokens": 0,
                        "prompt_tokens_reused": 0,
                        "output_tokens": 0,
                        "file_read_mb": 0.0,
                    }
                }
            )
            delta = ledger.data["strata_telemetry_delta"]
            self.assertEqual(delta["epoch_status"], "matched")
            self.assertEqual(delta["prompt_tokens"], 0)
            self.assertEqual(delta["prompt_tokens_reused"], 0)
            self.assertEqual(delta["prompt_tokens_read"], 0)
            self.assertEqual(delta["output_tokens"], 0)
            self.assertEqual(ledger.data["strata_expert_tier"]["file_mb_delta"], 0.0)
    def test_session_zero_hit_rate_preserved_in_final_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = RuntimeConfig(workspace_dir=Path(tmp), model_name="qwen4-35b-a3b")
            cfg.ensure_orchestrator_dirs()
            ledger = UsageLedger(cfg)
            ledger.mark_started(
                detected_ctx=131072,
                strata_metrics_snapshot={
                    "totals": {"since": "epoch-1", "requests": 1, "prompt_tokens": 100, "output_tokens": 20}
                },
            )
            ledger.record_strata_metrics_end(
                {
                    "totals": {"since": "epoch-1", "requests": 2, "prompt_tokens": 300, "output_tokens": 80},
                    "requests": [{"hit_rate": 0.0}],
                    "residency": {"hit_rate": 0.75},
                    "hardware": {"gpu_mem_used_bytes": 8_000_000_000},
                }
            )
            self.assertEqual(ledger.data["strata_expert_tier"]["hit_rate"], 0.0)
            plan = PhasePlan(
                plan_id="p-hr0",
                workspace=tmp,
                phases=[PhaseDefinition(id=1, name="P1", prompt="do")],
                active_phase_id=1,
            )
            _jp, _mp, report_obj, _md = ledger.generate_final_reports(plan, [], [])
            self.assertEqual(report_obj["expert_tier_activity"]["hit_rate"], 0.0)
            self.assertEqual(report_obj["inference_engine_summary"]["expert_cache"]["hit_rate"], 0.0)
    def test_session_expert_count_normalized_from_experts_total(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = RuntimeConfig(workspace_dir=Path(tmp), model_name="qwen4-35b-a3b")
            cfg.ensure_orchestrator_dirs()
            ledger = UsageLedger(cfg)
            ledger.mark_started(
                detected_ctx=131072,
                strata_metrics_snapshot={
                    "totals": {"since": "epoch-1", "requests": 1, "prompt_tokens": 100, "output_tokens": 10}
                },
            )
            ledger.record_strata_metrics_end(
                {
                    "engine": {"experts_total": 128, "expert_slots": 64, "drafting": "mtp", "kv_type": "int8"},
                    "totals": {"since": "epoch-1", "requests": 2, "prompt_tokens": 500, "output_tokens": 90},
                }
            )
            self.assertEqual(ledger.data["strata_expert_tier"]["experts_total"], 128)
            plan = PhasePlan(
                plan_id="p-exp",
                workspace=tmp,
                phases=[PhaseDefinition(id=1, name="P1", prompt="do")],
                active_phase_id=1,
            )
            _jp, _mp, report_obj, _md = ledger.generate_final_reports(plan, [], [])
            self.assertEqual(report_obj["expert_tier_activity"]["experts_total"], 128)
            self.assertEqual(report_obj["inference_engine_summary"]["expert_cache"]["experts_total"], 128)

class TestV144ModelScan(unittest.TestCase):
    """STR-06 optional read-only `strata scan` diagnostics."""
    def test_parse_single_json_and_jsonl_paths(self) -> None:
        single = parse_strata_scan_output(
            json.dumps({"found": ["model.strata"], "missing": [], "optional": ["mmproj.bin"]}),
            "",
            0,
        )
        self.assertTrue(single["ok"])
        self.assertEqual(single["parse_mode"], "json")
        self.assertEqual(single["found"], ["model.strata"])
        self.assertEqual(single["optional"], ["mmproj.bin"])
        jsonl = "\n".join([
            json.dumps({"event": "progress", "percent": 50}),
            json.dumps({"event": "result", "found": ["weights.gguf"], "missing": ["tokenizer.json"], "optional": []}),
        ])
        streamed = parse_strata_scan_output(jsonl, "", 0)
        self.assertTrue(streamed["ok"])
        self.assertEqual(streamed["parse_mode"], "jsonl")
        self.assertEqual(streamed["events_count"], 2)
        self.assertEqual(streamed["found"], ["weights.gguf"])
        self.assertEqual(streamed["missing"], ["tokenizer.json"])
        err_res = parse_strata_scan_output("", "invalid path", 2)
        self.assertFalse(err_res["ok"])
        self.assertEqual(err_res["status"], "diagnostic_nonzero")
        self.assertEqual(err_res["exit_code"], 2)
    def test_scan_model_files_readonly_subprocess_contract(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = RuntimeConfig(workspace_dir=Path(tmp))
            adapter = StrataAdapter(cfg)
            with patch("lapo.adapters.strata_adapter._resolve_cli_binary", return_value=None):
                missing_res = adapter.scan_model_files(tmp)
            self.assertFalse(missing_res["ok"])
            self.assertEqual(missing_res["status"], "cli_unavailable")
            fake_proc = SimpleNamespace(
                returncode=0,
                stdout=json.dumps({"found": ["qwen4.strata"], "missing": [], "optional": []}),
                stderr="",
            )
            with patch("lapo.adapters.strata_adapter._resolve_cli_binary", return_value="/bin/strata"), \
                 patch("lapo.adapters.strata_adapter.subprocess.run", return_value=fake_proc) as mock_run:
                res = adapter.scan_model_files(tmp, timeout_s=20)
            self.assertTrue(res["ok"])
            mock_run.assert_called_once()
            argv = mock_run.call_args[0][0]
            kwargs = mock_run.call_args[1]
            self.assertEqual(argv, ["/bin/strata", "scan", tmp, "--output", "json"])
            self.assertFalse(kwargs["shell"])
            self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
            self.assertEqual(kwargs["timeout"], 20)
            self.assertNotIn("--verify", argv)
    def test_cli_scan_model_and_reasoning_args(self) -> None:
        parser = build_parser()
        args = parser.parse_args([
            "run",
            "--workspace", ".",
            "--profile", "gyro_m_256k_native",
            "--reasoning-effort", "high",
            "--reasoning-budget-tokens", "0",
        ])
        self.assertEqual(args.reasoning_effort, "high")
        self.assertEqual(args.reasoning_budget_tokens, 0)
        buf = io.StringIO()
        scan_stub = {
            "ok": True,
            "status": "ok",
            "exit_code": 0,
            "parse_mode": "json",
            "found": ["a.gguf"],
            "missing": [],
            "optional": [],
            "summary": "Scan complete",
        }
        with patch.object(StrataAdapter, "scan_model_files", return_value=scan_stub), \
             patch("sys.stdout", buf):
            rc = cli_main(["scan-model", "/models/a", "--json"])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf.getvalue())
        self.assertEqual(parsed["found"], ["a.gguf"])
class TestV144ProfilesAndGUIRoundTrip(unittest.TestCase):
    """Profile naming honesty, context cap warning, and GUI/config round-trips."""
    def test_profile_alias_and_context_ceiling_warning(self) -> None:
        self.assertIs(STRATA_HOTROD_PROFILES, LAPO_EXECUTION_PROFILES)
        self.assertIn("gyro_m_256k_native", LAPO_EXECUTION_PROFILES)
        self.assertIn("does not load a model", LAPO_PROFILE_HELP_TEXT.lower())
        with tempfile.TemporaryDirectory() as tmp:
            bus = EventBus()
            logs = []
            bus.subscribe(lambda ev: logs.append(ev))
            cfg = RuntimeConfig(workspace_dir=Path(tmp), model_name="qwen4-35b-a3b", context_setting=262144)
            orch = ProjectOrchestrator(cfg, event_bus=bus)
            fake_insp = SimpleNamespace(
                reachable=True,
                detected_context_tokens=65536,
                active_model_ids=["qwen4-35b-a3b"],
                engine_version="0.1.75.1",
                engine_state="READY",
                error=None,
                vision_capability=VISION_UNKNOWN,
                vision_source=None,
                component_versions={"engine": "0.1.75.1"},
                capabilities=None,
            )
            with patch.object(orch.adapter, "inspect_server", return_value=fake_insp), \
                 patch.object(orch.adapter, "fetch_strata_metrics", return_value=None):
                orch._prepare_run([{"name": "P1", "prompt": "Work"}], resume=False)
            self.assertEqual(orch.context_manager.effective_ceiling, 65536)
            self.assertTrue(any("[CONTEXT WARNING]" in ev.message for ev in logs))
    def test_window_config_helpers_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = default_project_settings_state(UserSettings())
            self.assertIsNone(state["reasoning_effort"])
            self.assertIsNone(state["reasoning_budget_tokens"])
            fake_win = SimpleNamespace(
                var_api_url=SimpleNamespace(set=lambda v: None, get=lambda: "http://127.0.0.1:47831/v1"),
                var_api_key=SimpleNamespace(get=lambda: "strata-local"),
                var_workspace=SimpleNamespace(set=lambda v: None, get=lambda: tmp),
                var_skills=SimpleNamespace(set=lambda v: None, get=lambda: ""),
                var_model_display=SimpleNamespace(get=lambda: "qwen4-35b-a3b"),
                _discovered_models={},
                _settings_state=dict(state),
                _get_workspace_path_safe=lambda: Path(tmp),
            )
            apply_config_dict_to_state(
                fake_win,
                {"workspace_dir": tmp, "reasoning_effort": "medium", "reasoning_budget_tokens": 0},
            )
            self.assertEqual(fake_win._settings_state["reasoning_effort"], "medium")
            self.assertEqual(fake_win._settings_state["reasoning_budget_tokens"], 0)
            built = build_runtime_config(fake_win, require_model=False)
            self.assertEqual(built.reasoning_effort, "medium")
            self.assertEqual(built.reasoning_budget_tokens, 0)
    def test_gui_settings_dialog_and_phase_editor_roundtrip(self) -> None:
        self.assertIsNone(_parse_optional_budget_input(""))
        self.assertEqual(_parse_optional_budget_input("0"), 0)
        self.assertEqual(_parse_optional_budget_input("4096"), 4096)
        for bad in ("-5", "1.5", "abc"):
            with self.assertRaises(ValueError):
                _parse_optional_budget_input(bad)
        try:
            tk_root = tk.Tk()
            tk_root.withdraw()
        except tk.TclError:
            self.skipTest("Tkinter display unavailable in this environment")
            return
        try:
            theme = ThemeManager(tk_root)
            with tempfile.TemporaryDirectory() as tmp:
                init_state = default_project_settings_state(UserSettings())
                init_state["reasoning_effort"] = "high"
                init_state["reasoning_budget_tokens"] = 0
                dlg = SettingsDialog(
                    tk_root,
                    theme_manager=theme,
                    initial_state=init_state,
                    workspace_dir=Path(tmp),
                )
                self.assertEqual(dlg.var_reasoning_effort.get(), "high")
                self.assertEqual(dlg.var_reasoning_budget.get(), "0")
                self.assertIn("does not load a model", str(dlg.lbl_profile_help.cget("text")).lower())
                collected = dlg._collect_and_validate()
                self.assertEqual(collected["reasoning_effort"], "high")
                self.assertEqual(collected["reasoning_budget_tokens"], 0)
                dlg.var_reasoning_effort.set("inherit")
                dlg.var_reasoning_budget.set("")
                collected2 = dlg._collect_and_validate()
                self.assertIsNone(collected2["reasoning_effort"])
                self.assertIsNone(collected2["reasoning_budget_tokens"])
                dlg.destroy()
                editor = PhaseEditor(tk_root, theme_manager=theme)
                editor.set_phases([
                    {"name": "Legacy Phase", "prompt": "No reasoning keys"},
                    {"name": "Deep Audit", "prompt": "Audit", "reasoning_effort": "xhigh", "reasoning_budget_tokens": 0},
                ])
                editor.select_phase(1)
                self.assertEqual(editor.reasoning_effort_var.get(), "xhigh")
                self.assertEqual(editor.reasoning_budget_var.get(), "0")
                editor.set_plan_locked(True)
                phases_out = editor.get_phases()
                self.assertNotIn("reasoning_effort", phases_out[0])
                self.assertNotIn("reasoning_budget_tokens", phases_out[0])
                self.assertEqual(phases_out[1]["reasoning_effort"], "xhigh")
                self.assertEqual(phases_out[1]["reasoning_budget_tokens"], 0)
                editor.destroy()
        finally:
            tk_root.destroy()
if __name__ == "__main__":
    unittest.main()
