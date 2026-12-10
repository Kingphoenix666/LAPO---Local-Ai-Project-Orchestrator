"""Offline regression tests for v1.4.8 Workstream B (/metrics diagnostics & telemetry semantics)."""
from __future__ import annotations
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import requests
from lapo.adapters.strata_adapter import StrataAdapter
from lapo.config import RuntimeConfig
from lapo.core.usage_ledger import UsageLedger
from lapo.events import EventBus
from lapo.models import (
    CAPABILITY_SUPPORTED,
    CAPABILITY_UNKNOWN,
    CAPABILITY_UNSUPPORTED,
    PhaseDefinition,
    PhasePlan,
)
class _FakeGetResp:
    def __init__(self, status_code: int, content: bytes, content_type: str | None = None):
        self.status_code = status_code
        self.content = content
        self.headers = {}
        if content_type is not None:
            self.headers["Content-Type"] = content_type
class TestV148MetricsDiagnostics(unittest.TestCase):
    def _inspect_with_metrics_response(self, fake_get_side_effect):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = RuntimeConfig(workspace_dir=Path(tmp), model_name="qwen4-test")
            adapter = StrataAdapter(cfg, EventBus())
            api_models = {"qwen4-test": {"id": "qwen4-test", "owned_by": "strata"}}
            def routed_get(url, **kwargs):
                if url.endswith("/metrics"):
                    return fake_get_side_effect(url, **kwargs)
                return _FakeGetResp(404, b"not found", "text/plain")
            with patch("lapo.adapters.strata_adapter.requests.get", side_effect=routed_get),                  patch.object(adapter, "_query_api_models", return_value=(True, api_models, None)),                  patch.object(adapter, "count_tokens", return_value=(4, False)),                  patch.object(adapter, "_query_strata_cli_versions", return_value={"app": "0.2.29", "control": "0.1.78"}),                  patch("lapo.adapters.strata_adapter._resolve_cli_binary", return_value=None):
                insp = adapter.inspect_server()
            return insp, adapter.last_metrics_fetch_diagnostic
    def test_valid_json_metrics_marks_supported_and_available(self) -> None:
        body = json.dumps({"totals": {"since": 100, "prompt_tokens": 50, "output_tokens": 20}}).encode("utf-8")
        insp, diag = self._inspect_with_metrics_response(
            lambda url, **kw: _FakeGetResp(200, body, "application/json; charset=utf-8")
        )
        self.assertEqual(insp.capabilities.get_capability("metrics_json"), CAPABILITY_SUPPORTED)
        self.assertIsInstance(diag, dict)
        self.assertEqual(diag["status"], "available")
        self.assertEqual(diag["reason"], "ok")
        self.assertEqual(diag["content_type"], "application/json")
        self.assertEqual(diag["http_status"], 200)
        self.assertEqual(diag["endpoint"], "/metrics")
    def test_html_proxy_response_200_stays_unknown_and_records_sanitized_diag(self) -> None:
        html = b"<!DOCTYPE html><html><body>SECRET_HTML_TOKEN_XYZ Strata Desktop</body></html>"
        insp, diag = self._inspect_with_metrics_response(
            lambda url, **kw: _FakeGetResp(200, html, "text/html; charset=utf-8")
        )
        self.assertEqual(insp.capabilities.get_capability("metrics_json"), CAPABILITY_UNKNOWN)
        self.assertEqual(diag["status"], "unavailable")
        self.assertEqual(diag["reason"], "html_proxy_response")
        self.assertEqual(diag["content_type"], "text/html")
        self.assertEqual(diag["http_status"], 200)
        self.assertNotIn("SECRET_HTML_TOKEN_XYZ", json.dumps(diag))
    def test_html_body_with_misleading_content_type_detected_as_html_proxy(self) -> None:
        html = b"<html><head><title>Login</title></head><body>Proxy</body></html>"
        insp, diag = self._inspect_with_metrics_response(
            lambda url, **kw: _FakeGetResp(200, html, "application/json")
        )
        self.assertEqual(insp.capabilities.get_capability("metrics_json"), CAPABILITY_UNKNOWN)
        self.assertEqual(diag["reason"], "html_proxy_response")
    def test_empty_body_malformed_json_and_non_json_stay_unknown(self) -> None:
        cases = [
            (_FakeGetResp(200, b"", "application/json"), "empty_response"),
            (_FakeGetResp(200, b"{not valid json", "application/json"), "invalid_json"),
            (_FakeGetResp(200, b"# HELP prom_metric 1\nprom_metric 1\n", "text/plain"), "non_json_response"),
        ]
        for resp, expected_reason in cases:
            insp, diag = self._inspect_with_metrics_response(lambda url, r=resp, **kw: r)
            self.assertEqual(insp.capabilities.get_capability("metrics_json"), CAPABILITY_UNKNOWN)
            self.assertEqual(diag["status"], "unavailable")
            self.assertEqual(diag["reason"], expected_reason)
    def test_confirmed_non_html_404_405_501_marks_unsupported_but_html_404_stays_unknown(self) -> None:
        for code in (404, 405, 501):
            insp, diag = self._inspect_with_metrics_response(
                lambda url, c=code, **kw: _FakeGetResp(c, b'{"error":"not found"}', "application/json")
            )
            self.assertEqual(insp.capabilities.get_capability("metrics_json"), CAPABILITY_UNSUPPORTED)
            self.assertEqual(diag["reason"], f"http_{code}_unsupported")
        insp_html, diag_html = self._inspect_with_metrics_response(
            lambda url, **kw: _FakeGetResp(404, b"<!doctype html><html><body>404 proxy</body></html>", "text/html")
        )
        self.assertEqual(insp_html.capabilities.get_capability("metrics_json"), CAPABILITY_UNKNOWN)
        self.assertEqual(diag_html["reason"], "html_proxy_response")
    def test_timeout_and_connection_failure_stay_unknown(self) -> None:
        def raise_timeout(url, **kw):
            raise requests.Timeout("timed out")
        def raise_conn(url, **kw):
            raise requests.ConnectionError("refused")
        insp_t, diag_t = self._inspect_with_metrics_response(raise_timeout)
        self.assertEqual(insp_t.capabilities.get_capability("metrics_json"), CAPABILITY_UNKNOWN)
        self.assertEqual(diag_t["reason"], "timeout")
        insp_c, diag_c = self._inspect_with_metrics_response(raise_conn)
        self.assertEqual(insp_c.capabilities.get_capability("metrics_json"), CAPABILITY_UNKNOWN)
        self.assertEqual(diag_c["reason"], "connection_error")
    def test_usage_ledger_persists_sanitized_diagnostic_and_keeps_unavailable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = RuntimeConfig(workspace_dir=Path(tmp), model_name="qwen4-test")
            cfg.ensure_orchestrator_dirs()
            ledger = UsageLedger(cfg)
            dirty_diag = {
                "status": "unavailable",
                "reason": "html_proxy_response",
                "content_type": "text/html",
                "http_status": 200,
                "endpoint": "/metrics?token=SUPER_SECRET",
                "checked_at": "2026-12-10T10:00:00+00:00",
                "raw_html": "<html>SECRET_BODY</html>",
                "headers": {"Authorization": "Bearer TOP_SECRET"},
            }
            ledger.mark_started(strata_metrics_snapshot=None, metrics_fetch_diagnostic=dirty_diag)
            ledger.record_strata_metrics_end(None, metrics_fetch_diagnostic=dirty_diag)
            plan = PhasePlan(plan_id="test-plan", workspace=str(cfg.workspace_dir), phases=[PhaseDefinition(id=1, name="P1", prompt="test")], active_phase_id=1)
            json_p, md_p, report_obj, md_text = ledger.generate_final_reports(plan, [], [])
            summary = report_obj["inference_engine_summary"]
            self.assertEqual(summary["availability"], "unavailable")
            self.assertEqual(summary["telemetry_source"], "unavailable")
            self.assertIsNone(summary["measured_totals"]["prompt_tokens"])
            self.assertIsNone(summary["measured_totals"]["output_tokens"])
            self.assertEqual(summary["metrics_fetch"]["reason"], "html_proxy_response")
            self.assertEqual(summary["metrics_fetch"]["endpoint"], "/metrics")
            usage_text = (Path(tmp) / ".orchestrator" / "usage.json").read_text(encoding="utf-8")
            for secret in ("SUPER_SECRET", "SECRET_BODY", "TOP_SECRET", "raw_html", "Authorization"):
                self.assertNotIn(secret, usage_text)
                self.assertNotIn(secret, md_text)
                self.assertNotIn(secret, json_p.read_text(encoding="utf-8"))
            self.assertIn("html_proxy_response", md_text)
if __name__ == "__main__":
    unittest.main()
