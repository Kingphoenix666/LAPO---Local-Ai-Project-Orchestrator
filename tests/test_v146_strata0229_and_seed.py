"""Compatibility & regression tests for LAPO v1.4.6 (Strata 0.2.29, optional seed, search_text regex hint)."""
from __future__ import annotations
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from requests.structures import CaseInsensitiveDict
from lapo.adapters.strata_adapter import StrataAdapter
from lapo.adapters.strata_capabilities import normalize_strata_metrics
from lapo.cli import _load_config_from_args as load_cfg_from_args, build_parser
from lapo.config import RuntimeConfig
from lapo.core.file_lock_manager import FileLockManager
from lapo.core.usage_ledger import UsageLedger
from lapo.events import EventBus
from lapo.models import PhaseDefinition, PhasePlan
from lapo.tools.tool_schemas import TOOLS_SCHEMA
from lapo.tools.workspace_tools import WorkspaceTools
class _FakeResponse:
    def __init__(self, status_code: int = 200, *, json_body=None, lines=None, content: bytes = b"") -> None:
        self.status_code = status_code
        self._json_body = json_body
        self._lines = list(lines or [])
        if not content and json_body is not None:
            content = json.dumps(json_body).encode("utf-8")
        elif not content and self._lines:
            content = "\n".join(
                item if isinstance(item, str) else item.decode("utf-8", errors="replace")
                for item in self._lines
            ).encode("utf-8")
        self.content = content
        self.encoding = "utf-8"
        self.text = content.decode("utf-8", errors="replace") if content else ""
        ctype = "text/event-stream" if lines is not None else "application/json"
        self.headers = CaseInsensitiveDict({"Content-Type": ctype})
        self.closed = False
    def __enter__(self):
        return self
    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False
    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")
    def json(self):
        return self._json_body
    def iter_lines(self, decode_unicode: bool = False):
        for item in self._lines:
            yield item if decode_unicode else (item.encode("utf-8") if isinstance(item, str) else item)
    def close(self) -> None:
        self.closed = True
class TestV146Strata0229AndSeed(unittest.TestCase):
    def test_optional_seed_omitted_by_default_and_explicit_temperature_sent_with_tools(self) -> None:
        captured_payloads = []
        def fake_post(url, **kwargs):
            captured_payloads.append(dict(kwargs.get("json") or {}))
            return _FakeResponse(
                200,
                json_body={
                    "choices": [
                        {
                            "finish_reason": "tool_calls",
                            "message": {
                                "role": "assistant",
                                "content": "",
                                "tool_calls": [
                                    {
                                        "id": "call_1",
                                        "type": "function",
                                        "function": {"name": "list_dir", "arguments": '{"path": "."}'},
                                    }
                                ],
                            },
                        }
                    ],
                    "usage": {"prompt_tokens": 120, "completion_tokens": 18, "total_tokens": 138},
                },
            )
        with tempfile.TemporaryDirectory() as tmp:
            cfg_default = RuntimeConfig(workspace_dir=Path(tmp), model_name="qwen4-35b-a3b")
            adapter = StrataAdapter(cfg_default, EventBus())
            with patch("lapo.adapters.strata_adapter.requests.post", side_effect=fake_post):
                res = adapter.chat_completion(
                    [{"role": "user", "content": "list workspace"}],
                    tools_schema=TOOLS_SCHEMA,
                    max_tokens=1024,
                    stream=False,
                )
            self.assertEqual(res.finish_reason, "tool_calls")
            self.assertEqual(captured_payloads[-1]["temperature"], 0.15)
            self.assertNotIn("seed", captured_payloads[-1])
            self.assertIn("tools", captured_payloads[-1])
            for seed_val in (0, 42):
                cfg_seeded = RuntimeConfig(workspace_dir=Path(tmp), model_name="qwen4-35b-a3b", seed=seed_val)
                adapter_s = StrataAdapter(cfg_seeded, EventBus())
                with patch("lapo.adapters.strata_adapter.requests.post", side_effect=fake_post):
                    adapter_s.chat_completion(
                        [{"role": "user", "content": "list workspace"}],
                        tools_schema=TOOLS_SCHEMA,
                        max_tokens=1024,
                        stream=False,
                    )
                self.assertEqual(captured_payloads[-1]["seed"], seed_val)
                self.assertEqual(captured_payloads[-1]["temperature"], 0.15)
            with self.assertRaises(ValueError):
                RuntimeConfig(workspace_dir=Path(tmp), model_name="qwen4-35b-a3b", seed=True)  # type: ignore[arg-type]
    def test_cli_and_config_roundtrip_optional_seed(self) -> None:
        parser = build_parser()
        with tempfile.TemporaryDirectory() as tmp:
            cfg = RuntimeConfig(workspace_dir=Path(tmp), model_name="qwen4-35b-a3b", seed=1337)
            restored = RuntimeConfig.from_dict({**cfg.to_safe_dict(), "workspace_dir": str(cfg.workspace_dir)})
            self.assertEqual(restored.seed, 1337)
            cfg_none = RuntimeConfig(workspace_dir=Path(tmp), model_name="qwen4-35b-a3b")
            self.assertIsNone(RuntimeConfig.from_dict({**cfg_none.to_safe_dict(), "workspace_dir": str(cfg_none.workspace_dir)}).seed)
            args = parser.parse_args(["run", "--workspace", tmp, "--seed", "777"])
            loaded = load_cfg_from_args(args)
            cli_cfg = loaded[0] if isinstance(loaded, tuple) else loaded
            self.assertEqual(cli_cfg.seed, 777)
    def test_strata_0229_metrics_fixture_component_version_separation_and_hotrod_compat(self) -> None:
        snap_start_0229 = {
            "engine": {
                "model": "qwen4-35b-a3b",
                "family": "qwen4",
                "version": "0.1.77",
                "max_context": 262144,
                "drafting": "dflash2",
                "kv_type": "int8",
                "expert_slots": 1600,
                "experts_total": 24576,
                "expert_cache_mib": 2048,
            },
            "totals": {
                "since": "1796740000.125",
                "requests": 1,
                "prompt_tokens": 1000,
                "prompt_tokens_reused": 400,
                "output_tokens": 120,
                "prompt_ms": 1500.0,
                "decode_ms": 6000.0,
                "drafts_offered": 100,
                "drafts_accepted": 82,
            },
        }
        snap_end_0229 = {
            "engine": dict(snap_start_0229["engine"]),
            "totals": {
                "since": "1796740000.125",
                "requests": 6,
                "prompt_tokens": 11000,
                "prompt_tokens_reused": 9400,
                "output_tokens": 1120,
                "prompt_ms": 6500.0,
                "decode_ms": 56000.0,
                "drafts_offered": 900,
                "drafts_accepted": 762,
            },
            "conversation_cache": {
                "enabled": True,
                "budget_mib": 3072,
                "slots": 4,
                "parks": 0,
                "restores": 0,
                "evictions": 0,
                "reused_tokens": 9400,
            },
            "requests": [{"hit_rate": 0.612, "decode_tok_s": 20.0, "prompt_tokens": 2200, "output_tokens": 200}],
            "hardware": {"gpu_util": 68.0, "gpu_mem_used": 10200000000, "gpu_mem_total": 12878610432, "ram_used": 24000000000},
            "hardware_static": {"gpu_name": "NVIDIA GeForce RTX 4070", "cpu_name": "13th Gen Intel Core i5-13600K"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            cfg = RuntimeConfig(workspace_dir=Path(tmp), model_name="qwen4-35b-a3b")
            cfg.ensure_orchestrator_dirs()
            ledger = UsageLedger(cfg)
            ledger.mark_started(
                detected_ctx=262144,
                engine_version="0.1.72",
                strata_metrics_snapshot=snap_start_0229,
                component_versions={"app": "0.2.29", "control": "0.1.77", "engine": "0.1.72", "service": "strata"},
            )
            ledger.record_strata_metrics_end(snap_end_0229)
            self.assertEqual(ledger.data["component_versions"]["app"], "0.2.29")
            self.assertEqual(ledger.data["component_versions"]["control"], "0.1.77")
            self.assertEqual(ledger.data["component_versions"]["engine"], "0.1.72")
            delta = ledger.data["strata_telemetry_delta"]
            self.assertEqual(delta["epoch_status"], "matched")
            self.assertFalse(delta["epoch_reset"])
            self.assertEqual(delta["prompt_tokens"], 10000)
            self.assertEqual(delta["prompt_tokens_reused"], 9000)
            self.assertEqual(delta["prompt_reuse_pct"], 90.0)
            self.assertEqual(delta["output_tokens"], 1000)
            self.assertEqual(delta["weighted_decode_tok_s"], 20.0)
            self.assertEqual(delta["draft_accept_pct"], 85.0)
            self.assertEqual(ledger.data["strata_expert_tier"]["drafting"], "dflash2")
            self.assertEqual(ledger.data["strata_expert_tier"]["experts_total"], 24576)
            self.assertEqual(ledger.data["strata_expert_tier"]["hit_rate"], 0.612)
            self.assertIsNone(ledger.data["strata_expert_tier"]["file_mb_delta"])
            self.assertEqual(ledger.build_inference_engine_summary()["availability"], "complete")
        hotrod_norm = normalize_strata_metrics(
            {
                "engine": {
                    "family": "hotrod_qwen",
                    "version": "0.1.72",
                    "drafting": "mtp",
                    "max_context": 524288,
                    "loop": "looper.v2",
                    "loop_passes": 2,
                },
                "totals": {"since": "1796740100.0", "requests": 2, "prompt_tokens": 2000, "output_tokens": 300},
            }
        )
        self.assertIsNotNone(hotrod_norm)
        self.assertEqual(hotrod_norm["engine"]["engine_family"], "hotrod_qwen")
        self.assertEqual(hotrod_norm["engine"]["drafting"], "mtp")
        self.assertEqual(hotrod_norm["engine"]["loop"], "looper.v2")
    def test_thinking_immediately_followed_by_code_fence_streaming_and_non_streaming(self) -> None:
        sse_lines = [
            'data: {"choices":[{"delta":{"content":"<think>planning the fix"}}]}',
            'data: {"choices":[{"delta":{"content":"</thi"}}]}',
            'data: {"choices":[{"delta":{"content":"nk>```python\\ndef ok():\\n    return 42\\n```"}}]}',
            'data: {"choices":[{"delta":{},"finish_reason":"stop"}],"usage":{"prompt_tokens":50,"completion_tokens":30,"total_tokens":80}}',
            "data: [DONE]",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            cfg = RuntimeConfig(workspace_dir=Path(tmp), model_name="qwen4-35b-a3b")
            adapter = StrataAdapter(cfg, EventBus())
            with patch(
                "lapo.adapters.strata_adapter.requests.post",
                return_value=_FakeResponse(200, lines=sse_lines),
            ):
                res_stream = adapter.chat_completion(
                    [{"role": "user", "content": "write ok()"}],
                    max_tokens=512,
                    stream=True,
                )
            self.assertIn("planning the fix", res_stream.message.get("reasoning_content", ""))
            self.assertEqual(
                res_stream.message.get("content"),
                "```python\ndef ok():\n    return 42\n```",
            )
            with patch(
                "lapo.adapters.strata_adapter.requests.post",
                return_value=_FakeResponse(
                    200,
                    json_body={
                        "choices": [
                            {
                                "finish_reason": "stop",
                                "message": {
                                    "role": "assistant",
                                    "content": "<think>short thought</think>```js\nexport const x = 1;\n```",
                                },
                            }
                        ],
                        "usage": {"prompt_tokens": 40, "completion_tokens": 22, "total_tokens": 62},
                    },
                ),
            ):
                res_non_stream = adapter.chat_completion(
                    [{"role": "user", "content": "write x"}],
                    max_tokens=512,
                    stream=False,
                )
            self.assertEqual(res_non_stream.message.get("reasoning_content"), "short thought")
            self.assertEqual(res_non_stream.message.get("content"), "```js\nexport const x = 1;\n```")
    def test_custom_model_id_up_to_128_chars_preserved_without_truncation(self) -> None:
        long_model_id = ("custom-org/" + ("qwen4-35b-a3b-iq4xs-v0229-" * 5))[:128]
        self.assertEqual(len(long_model_id), 128)
        captured = []
        def fake_post(url, **kwargs):
            captured.append(dict(kwargs.get("json") or {}))
            return _FakeResponse(
                200,
                json_body={
                    "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "ok"}}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12},
                },
            )
        with tempfile.TemporaryDirectory() as tmp:
            cfg = RuntimeConfig(workspace_dir=Path(tmp), model_name=long_model_id)
            cfg.ensure_orchestrator_dirs()
            self.assertEqual(RuntimeConfig.from_dict({**cfg.to_safe_dict(), "workspace_dir": str(cfg.workspace_dir)}).model_name, long_model_id)
            adapter = StrataAdapter(cfg, EventBus())
            with patch("lapo.adapters.strata_adapter.requests.post", side_effect=fake_post):
                adapter.chat_completion([{"role": "user", "content": "hi"}], max_tokens=64, stream=False)
            self.assertEqual(captured[-1]["model"], long_model_id)
            norm = normalize_strata_metrics(
                {
                    "engine": {"model": long_model_id, "version": "0.1.77", "drafting": "mtp"},
                    "totals": {"since": "1796740200.0", "requests": 1, "prompt_tokens": 10, "output_tokens": 2},
                }
            )
            self.assertEqual(norm["engine"]["model"], long_model_id)
            ledger = UsageLedger(cfg)
            ledger.mark_started(
                detected_ctx=131072,
                strata_metrics_snapshot={
                    "engine": {"model": long_model_id, "version": "0.1.77"},
                    "totals": {"since": "1796740200.0", "requests": 1, "prompt_tokens": 10, "output_tokens": 2},
                },
            )
            plan = PhasePlan(
                plan_id="p-128",
                workspace=tmp,
                phases=[PhaseDefinition(id=1, name="P1", prompt="do")],
                active_phase_id=1,
            )
            _jp, _mp, report_obj, _md = ledger.generate_final_reports(plan, [], [])
            self.assertEqual(ledger.data["active_model"], long_model_id)
            self.assertEqual(report_obj["inference_engine_summary"]["model_id"], long_model_id)
            self.assertIn(long_model_id, _md)
    def test_stream_options_include_usage_fallback_when_rejected(self) -> None:
        seen_payloads = []
        responses = [
            _FakeResponse(
                400,
                content=b'{"error":{"message":"Unsupported parameter: stream_options.include_usage"}}',
            ),
            _FakeResponse(
                200,
                lines=[
                    'data: {"choices":[{"delta":{"content":"fallback ok"}}]}',
                    'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}',
                    "data: [DONE]",
                ],
            ),
        ]
        def fake_post(url, **kwargs):
            seen_payloads.append(dict(kwargs.get("json") or {}))
            return responses.pop(0)
        with tempfile.TemporaryDirectory() as tmp:
            cfg = RuntimeConfig(workspace_dir=Path(tmp), model_name="custom-openai-compatible")
            adapter = StrataAdapter(cfg, EventBus())
            with patch("lapo.adapters.strata_adapter.requests.post", side_effect=fake_post):
                res = adapter.chat_completion(
                    [{"role": "user", "content": "ping"}],
                    max_tokens=256,
                    stream=True,
                )
            self.assertEqual(len(seen_payloads), 2)
            self.assertEqual(seen_payloads[0].get("stream_options"), {"include_usage": True})
            self.assertNotIn("stream_options", seen_payloads[1])
            self.assertEqual(res.message.get("content"), "fallback ok")
    def test_search_text_literal_zero_matches_adds_regex_hint_only_when_appropriate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "demo.js").write_text("const ctx = canvas.getContext('2d');\n", encoding="utf-8")
            cfg = RuntimeConfig(workspace_dir=ws, model_name="qwen4-35b-a3b", max_api_retries=2, retry_backoff_s=0)
            cfg.ensure_orchestrator_dirs()
            tools = WorkspaceTools(config=cfg, lock_manager=FileLockManager(config=cfg, event_bus=EventBus()), verification_manager=None, event_bus=EventBus(), get_active_verification_commands=None, stop_event=None)
            res_regex_like = json.loads(tools._handle_search_text({"query": r"canvas|ctx\.|document", "path": "."}))
            self.assertEqual(res_regex_like["matches"], [])
            self.assertIn("hint", res_regex_like)
            self.assertIn("is_regex=true", res_regex_like["hint"])
            res_regex_on = json.loads(
                tools._handle_search_text({"query": r"canvas|ctx\.|document", "path": ".", "is_regex": True})
            )
            self.assertEqual(len(res_regex_on["matches"]), 1)
            self.assertNotIn("hint", res_regex_on)
            res_plain = json.loads(tools._handle_search_text({"query": "definitely_missing_token", "path": "."}))
            self.assertEqual(res_plain["matches"], [])
            self.assertNotIn("hint", res_plain)
if __name__ == "__main__":
    unittest.main()
