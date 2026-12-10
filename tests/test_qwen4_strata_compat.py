"""Targeted regression tests for Strata Qwen4 (q4_lite) reasoning_effort=xhigh,
opt-in model-scoped sampling overrides, streaming </think>+code-fence parsing, and honest telemetry.
"""
from __future__ import annotations
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from requests.structures import CaseInsensitiveDict
from lapo.adapters.strata_adapter import StrataAdapter
from lapo.adapters.strata_capabilities import inspect_runtime_capabilities
from lapo.cli import _load_config_from_args as load_cfg_from_args, build_parser
from lapo.config import QWEN4_THINKING_SAMPLING_DEFAULTS, RuntimeConfig, UserSettings
from lapo.core.usage_ledger import UsageLedger
from lapo.events import EventBus
from lapo.models import (
    CAPABILITY_SUPPORTED,
    CAPABILITY_UNKNOWN,
    CAPABILITY_UNSUPPORTED,
    resolve_reasoning_policy,
)
from lapo.ui.window_config_helpers import (
    apply_config_dict_to_state,
    build_runtime_config,
    default_project_settings_state,
)
class _FakeHTTPResp:
    def __init__(self, status_code: int = 200, *, json_body=None, lines=None) -> None:
        self.status_code = status_code
        self._json_body = json_body
        self._lines = list(lines or [])
        if json_body is not None:
            raw = json.dumps(json_body).encode("utf-8")
            ctype = "application/json"
        else:
            raw = "\n".join(self._lines).encode("utf-8")
            ctype = "text/event-stream"
        self.content = raw
        self.encoding = "utf-8"
        self.text = raw.decode("utf-8", errors="replace")
        self.headers = CaseInsensitiveDict({"Content-Type": ctype})
    def __enter__(self):
        return self
    def __exit__(self, exc_type, exc, tb):
        return False
    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")
    def json(self):
        return self._json_body
    def iter_lines(self, decode_unicode: bool = False):
        for ln in self._lines:
            yield ln if decode_unicode else ln.encode("utf-8")
    def close(self) -> None:
        pass
class TestQwen4StrataCompat(unittest.TestCase):
    MODEL_ID = "qwen4-35b-a3b-gsq-rco-iq3_xxs"
    def test_verified_strata_qwen4_enables_xhigh_and_records_source(self) -> None:
        captured = []
        def fake_post(url, **kwargs):
            captured.append(dict(kwargs.get("json") or {}))
            return _FakeHTTPResp(
                200,
                json_body={
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {
                                "role": "assistant",
                                "reasoning_content": "deep check",
                                "content": "OK",
                            },
                        }
                    ],
                    "usage": {
                        "prompt_tokens": 50,
                        "completion_tokens": 20,
                        "completion_tokens_details": {"reasoning_tokens": 12},
                    },
                },
            )
        api_models = {
            self.MODEL_ID: {
                "id": self.MODEL_ID,
                "owned_by": "strata",
                "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
                "context_length": 524288,
            }
        }
        local_cfg = {
            "exe": "component:strata-q4-lite",
            "arch": "qwen4exp_q4_lite",
            "model_source": "strata_pack",
            "effort": "high",
            "qwen4_mtp_mode": "auto",
        }
        cli_engines = {
            "q4_lite": {"version": "0.1.77", "backend": "cuda", "in_use": True},
        }
        with tempfile.TemporaryDirectory() as tmp:
            cfg = RuntimeConfig(workspace_dir=Path(tmp), model_name=self.MODEL_ID, reasoning_effort="xhigh")
            adapter = StrataAdapter(cfg, EventBus())
            with patch.object(adapter, "_safe_get_json", return_value=None), \
                 patch.object(adapter, "_query_api_models", return_value=(True, api_models, None)), \
                 patch.object(adapter, "count_tokens", return_value=(4, False)), \
                 patch.object(adapter, "_query_strata_cli_versions", return_value={"app": "0.2.29", "control": "0.1.78"}), \
                 patch.object(adapter, "_query_strata_local_model_config", return_value=local_cfg), \
                 patch.object(adapter, "_query_strata_cli_engines", return_value=cli_engines), \
                 patch("lapo.adapters.strata_adapter._resolve_cli_binary", return_value="strata.cmd"):
                insp = adapter.inspect_server()
            self.assertTrue(insp.api_ready)
            self.assertEqual(insp.engine_version, "0.1.77")
            self.assertEqual(insp.component_versions["app"], "0.2.29")
            self.assertEqual(insp.component_versions["control"], "0.1.78")
            self.assertEqual(insp.component_versions["engine"], "0.1.77")
            self.assertEqual(insp.capabilities.provider, "strata")
            self.assertEqual(insp.capabilities.engine_family, "qwen4")
            self.assertEqual(insp.capabilities.backend, "cuda")
            self.assertEqual(insp.capabilities.model_source, "strata_pack")
            self.assertEqual(insp.capabilities.get_capability("reasoning_effort"), CAPABILITY_SUPPORTED)
            self.assertEqual(
                insp.capabilities.capability_sources.get("reasoning_effort"),
                "strata_qwen4_compat(q4_lite=0.1.77)",
            )
            self.assertEqual(insp.capabilities.get_capability("reasoning_budget"), CAPABILITY_UNKNOWN)
            self.assertEqual(insp.capabilities.get_capability("vision"), CAPABILITY_UNSUPPORTED)
            self.assertEqual(insp.capabilities.get_capability("metrics_json"), CAPABILITY_UNSUPPORTED)
            with patch("lapo.adapters.strata_adapter.requests.post", side_effect=fake_post):
                adapter.chat_completion(
                    [{"role": "user", "content": "hi"}],
                    max_tokens=256,
                    stream=False,
                    reasoning_effort="xhigh",
                    reasoning_budget_tokens=None,
                )
            self.assertEqual(captured[-1]["reasoning_effort"], "xhigh")
            self.assertNotIn("reasoning_budget_tokens", captured[-1])
            self.assertEqual(captured[-1]["temperature"], 0.15)
            for k in QWEN4_THINKING_SAMPLING_DEFAULTS:
                self.assertNotIn(k, captured[-1])
    def test_exact_model_required_and_unverified_engine_remains_unknown_unless_opt_in(self) -> None:
        api_models = {
            self.MODEL_ID: {"id": self.MODEL_ID, "owned_by": "strata", "engine_family": "qwen4"},
            "qwen3.8-flash-next-gyro-gyro-m": {"id": "qwen3.8-flash-next-gyro-gyro-m", "owned_by": "strata"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            cfg_other = RuntimeConfig(workspace_dir=Path(tmp), model_name="qwen3.8-flash-next-gyro-gyro-m")
            adapter_other = StrataAdapter(cfg_other, EventBus())
            with patch.object(adapter_other, "_safe_get_json", return_value=None), \
                 patch.object(adapter_other, "_query_api_models", return_value=(True, api_models, None)), \
                 patch.object(adapter_other, "count_tokens", return_value=(4, False)), \
                 patch.object(adapter_other, "_query_strata_cli_versions", return_value={"app": "0.2.29", "control": "0.1.78"}), \
                 patch.object(adapter_other, "_query_strata_local_model_config", return_value=None), \
                 patch("lapo.adapters.strata_adapter._resolve_cli_binary", return_value="strata.cmd"):
                insp_other = adapter_other.inspect_server()
            self.assertEqual(insp_other.capabilities.engine_family, "unknown")
            self.assertEqual(insp_other.capabilities.get_capability("reasoning_effort"), CAPABILITY_UNKNOWN)
        caps_no_ver, _, _ = inspect_runtime_capabilities(
            model_id=self.MODEL_ID,
            api_ok=True,
            model_obj={"id": self.MODEL_ID, "owned_by": "strata"},
            props=None,
            model_props=None,
            status={"engine_family": "q4_lite"},
            metrics=None,
            metrics_checked=True,
            vision_capability="unavailable",
            vision_source="models",
            cli_available=True,
            engine_version=None,
        )
        self.assertEqual(caps_no_ver.engine_family, "qwen4")
        self.assertEqual(caps_no_ver.get_capability("reasoning_effort"), CAPABILITY_UNKNOWN)
        caps_old_ver, _, _ = inspect_runtime_capabilities(
            model_id=self.MODEL_ID,
            api_ok=True,
            model_obj={"id": self.MODEL_ID, "owned_by": "strata"},
            props=None,
            model_props=None,
            status={"engine_family": "q4_lite", "engine": "0.1.76"},
            metrics=None,
            metrics_checked=True,
            vision_capability="unavailable",
            vision_source="models",
            cli_available=True,
            engine_version="0.1.76",
        )
        self.assertEqual(caps_old_ver.get_capability("reasoning_effort"), CAPABILITY_UNKNOWN)
        captured = []
        def fake_post(url, **kwargs):
            captured.append(dict(kwargs.get("json") or {}))
            return _FakeHTTPResp(200, json_body={"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "OK"}}]})
        with tempfile.TemporaryDirectory() as tmp:
            cfg_opt = RuntimeConfig(
                workspace_dir=Path(tmp),
                model_name=self.MODEL_ID,
                strata_qwen4_effort_opt_in=True,
            )
            adp = StrataAdapter(cfg_opt, EventBus())
            adp.capabilities = caps_no_ver
            with patch("lapo.adapters.strata_adapter.requests.post", side_effect=fake_post):
                adp.chat_completion([{"role": "user", "content": "hi"}], max_tokens=64, stream=False, reasoning_effort="xhigh")
            self.assertEqual(captured[-1].get("reasoning_effort"), "xhigh")
            adp.capabilities.set_capability("reasoning_effort", CAPABILITY_UNSUPPORTED, "/props")
            with patch("lapo.adapters.strata_adapter.requests.post", side_effect=fake_post):
                adp.chat_completion([{"role": "user", "content": "hi"}], max_tokens=64, stream=False, reasoning_effort="xhigh")
            self.assertNotIn("reasoning_effort", captured[-1])
    def test_non_strata_providers_and_other_families_keep_existing_gating(self) -> None:
        captured = []
        def fake_post(url, **kwargs):
            captured.append(dict(kwargs.get("json") or {}))
            return _FakeHTTPResp(200, json_body={"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "OK"}}]})
        for prov_owner in ("ollama", "lmstudio", "llama.cpp", "openai"):
            caps, _, _ = inspect_runtime_capabilities(
                model_id=self.MODEL_ID,
                api_ok=True,
                model_obj={"id": self.MODEL_ID, "owned_by": prov_owner, "engine_family": "qwen4"},
                props=None,
                model_props=None,
                status=None,
                metrics=None,
                metrics_checked=False,
                vision_capability="unknown",
                vision_source=None,
                cli_available=False,
                engine_version="0.1.77",
            )
            self.assertEqual(caps.get_capability("reasoning_effort"), CAPABILITY_UNKNOWN)
            with tempfile.TemporaryDirectory() as tmp:
                cfg = RuntimeConfig(
                    workspace_dir=Path(tmp),
                    model_name=self.MODEL_ID,
                    qwen4_sampling_profile=True,
                    strata_qwen4_effort_opt_in=True,
                )
                adp = StrataAdapter(cfg, EventBus())
                adp.capabilities = caps
                with patch("lapo.adapters.strata_adapter.requests.post", side_effect=fake_post):
                    adp.chat_completion([{"role": "user", "content": "hi"}], max_tokens=64, stream=False, reasoning_effort="xhigh")
                self.assertNotIn("reasoning_effort", captured[-1])
                for k in QWEN4_THINKING_SAMPLING_DEFAULTS:
                    self.assertNotIn(k, captured[-1])
    def test_qwen4_opt_in_sampling_profile_and_backward_compat_serialization(self) -> None:
        captured = []
        def fake_post(url, **kwargs):
            captured.append(dict(kwargs.get("json") or {}))
            return _FakeHTTPResp(200, json_body={"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "OK"}}]})
        with tempfile.TemporaryDirectory() as tmp:
            cfg_def = RuntimeConfig(workspace_dir=Path(tmp), model_name=self.MODEL_ID)
            self.assertEqual(cfg_def.temperature, 0.15)
            d_def = cfg_def.to_safe_dict()
            self.assertNotIn("qwen4_sampling_profile", d_def)
            self.assertNotIn("sampling_overrides", d_def)
            self.assertNotIn("strata_qwen4_effort_opt_in", d_def)
            cfg_q4 = RuntimeConfig(
                workspace_dir=Path(tmp),
                model_name=self.MODEL_ID,
                temperature=1.0,
                seed=42,
                reasoning_effort="xhigh",
                qwen4_sampling_profile=True,
            )
            restored = RuntimeConfig.from_dict(cfg_q4.to_safe_dict())
            self.assertTrue(restored.qwen4_sampling_profile)
            self.assertEqual(restored.temperature, 1.0)
            self.assertEqual(restored.seed, 42)
            self.assertEqual(restored.reasoning_effort, "xhigh")
            adp = StrataAdapter(cfg_q4, EventBus())
            adp.capabilities.provider = "strata"
            adp.capabilities.engine_family = "qwen4"
            adp.capabilities.set_capability("reasoning_effort", CAPABILITY_SUPPORTED, "strata_qwen4_compat(q4_lite=0.1.77)")
            with patch("lapo.adapters.strata_adapter.requests.post", side_effect=fake_post):
                adp.chat_completion([{"role": "user", "content": "hi"}], max_tokens=64, stream=False, reasoning_effort="xhigh")
            payload = captured[-1]
            self.assertEqual(payload["temperature"], 1.0)
            self.assertEqual(payload["seed"], 42)
            self.assertEqual(payload["reasoning_effort"], "xhigh")
            for k, expected in QWEN4_THINKING_SAMPLING_DEFAULTS.items():
                self.assertEqual(payload[k], expected)
            adp_gyro = StrataAdapter(
                RuntimeConfig(workspace_dir=Path(tmp), model_name="qwen3.8-flash-next-gyro-gyro-m", qwen4_sampling_profile=True),
                EventBus(),
            )
            adp_gyro.capabilities.provider = "strata"
            adp_gyro.capabilities.engine_family = "qwen"
            with patch("lapo.adapters.strata_adapter.requests.post", side_effect=fake_post):
                adp_gyro.chat_completion([{"role": "user", "content": "hi"}], max_tokens=64, stream=False)
            for k in QWEN4_THINKING_SAMPLING_DEFAULTS:
                self.assertNotIn(k, captured[-1])
    def test_streaming_close_think_immediately_followed_by_code_fence(self) -> None:
        sse_lines = [
            'data: {"choices":[{"delta":{"content":"<think>check edge"}}]}',
            'data: {"choices":[{"delta":{"content":" case</thi"}}]}',
            'data: {"choices":[{"delta":{"content":"nk>```js\\nconst x = 1;\\n```"}}]}',
            'data: {"choices":[{"delta":{},"finish_reason":"stop"}],"usage":{"prompt_tokens":10,"completion_tokens":15,"completion_tokens_details":{"reasoning_tokens":5}}}',
            "data: [DONE]",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            cfg = RuntimeConfig(workspace_dir=Path(tmp), model_name=self.MODEL_ID)
            adp = StrataAdapter(cfg, EventBus())
            with patch("lapo.adapters.strata_adapter.requests.post", return_value=_FakeHTTPResp(200, lines=sse_lines)):
                res = adp.chat_completion([{"role": "user", "content": "code"}], max_tokens=128, stream=True)
            self.assertEqual(res.message.get("reasoning_content"), "check edge case")
            self.assertEqual(res.message.get("content"), "```js\nconst x = 1;\n```")
    def test_phase_override_inherit_cli_and_window_config_roundtrip(self) -> None:
        eff1, bud1 = resolve_reasoning_policy(global_effort="xhigh", global_budget_tokens=None, phase_effort="low", phase_budget_tokens=None)
        self.assertEqual((eff1, bud1), ("low", None))
        eff2, bud2 = resolve_reasoning_policy(global_effort="xhigh", global_budget_tokens=None, phase_effort="inherit", phase_budget_tokens=None)
        self.assertEqual((eff2, bud2), ("xhigh", None))
        parser = build_parser()
        with tempfile.TemporaryDirectory() as tmp:
            args = parser.parse_args([
                "run",
                "--workspace", tmp,
                "--temperature", "1.0",
                "--seed", "42",
                "--reasoning-effort", "xhigh",
                "--qwen4-sampling-profile",
                "--strata-qwen4-effort-opt-in",
            ])
            loaded = load_cfg_from_args(args)
            cli_cfg = loaded[0] if isinstance(loaded, tuple) else loaded
            self.assertEqual(cli_cfg.temperature, 1.0)
            self.assertEqual(cli_cfg.seed, 42)
            self.assertEqual(cli_cfg.reasoning_effort, "xhigh")
            self.assertTrue(cli_cfg.qwen4_sampling_profile)
            self.assertTrue(cli_cfg.strata_qwen4_effort_opt_in)
            state = default_project_settings_state(UserSettings())
            fake_win = SimpleNamespace(
                var_api_url=SimpleNamespace(set=lambda v: None, get=lambda: "http://127.0.0.1:47831/v1"),
                var_api_key=SimpleNamespace(get=lambda: "strata-local"),
                var_workspace=SimpleNamespace(set=lambda v: None, get=lambda: tmp),
                var_skills=SimpleNamespace(set=lambda v: None, get=lambda: ""),
                var_model_display=SimpleNamespace(get=lambda: self.MODEL_ID),
                _discovered_models={},
                _settings_state=dict(state),
                _get_workspace_path_safe=lambda: Path(tmp),
            )
            apply_config_dict_to_state(
                fake_win,
                {
                    "workspace_dir": tmp,
                    "qwen4_sampling_profile": True,
                    "sampling_overrides": {"top_k": 20},
                    "strata_qwen4_effort_opt_in": True,
                },
            )
            built = build_runtime_config(fake_win, require_model=False)
            self.assertTrue(built.qwen4_sampling_profile)
            self.assertEqual(built.sampling_overrides, {"top_k": 20})
            self.assertTrue(built.strata_qwen4_effort_opt_in)
    def test_honest_unavailable_telemetry_in_ledger_when_metrics_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = RuntimeConfig(workspace_dir=Path(tmp), model_name=self.MODEL_ID)
            ledger = UsageLedger(cfg)
            ledger.mark_started(
                detected_ctx=524288,
                engine_version="0.1.77",
                strata_metrics_snapshot=None,
                component_versions={"app": "0.2.29", "control": "0.1.78", "engine": "0.1.77"},
                runtime_capabilities={"provider": "strata", "engine_family": "qwen4", "model_id": self.MODEL_ID},
            )
            ledger.begin_phase_telemetry(1, "ARCHITECTURE.md", None)
            ledger.end_phase_telemetry(1, "ARCHITECTURE.md", "completed", None)
            summary = ledger.build_inference_engine_summary()
            self.assertEqual(summary["availability"], "unavailable")
            self.assertEqual(summary["engine_family"], "qwen4")
            self.assertEqual(summary["engine_version"], "0.1.77")
            self.assertIsNone(summary["measured_totals"]["weighted_decode_tok_s"])
    def test_settings_dialog_preserves_qwen4_opt_in_fields(self) -> None:
        import tkinter as tk
        from lapo.ui.settings_dialog import SettingsDialog
        from lapo.ui.theme_manager import ThemeManager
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
                init_state["qwen4_sampling_profile"] = True
                init_state["sampling_overrides"] = {"top_k": 20}
                init_state["strata_qwen4_effort_opt_in"] = True
                dlg = SettingsDialog(
                    tk_root,
                    theme_manager=theme,
                    initial_state=init_state,
                    workspace_dir=Path(tmp),
                )
                collected = dlg._collect_and_validate()
                self.assertTrue(dlg.var_qwen4_sampling_profile.get())
                self.assertTrue(collected["qwen4_sampling_profile"])
                self.assertEqual(collected["sampling_overrides"], {"top_k": 20})
                self.assertTrue(collected["strata_qwen4_effort_opt_in"])
                dlg.var_qwen4_sampling_profile.set(False)
                self.assertFalse(dlg._collect_and_validate()["qwen4_sampling_profile"])
                dlg.destroy()
        finally:
            tk_root.destroy()
if __name__ == "__main__":
    unittest.main()
