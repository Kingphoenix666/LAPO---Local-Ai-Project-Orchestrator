"""
Regression tests for LAPO v1.3.1 Stages 1 & 2:
1. Strata server with Vision ON -> detects available, sends image cleanly.
2. Strata server Text-only -> detects unavailable, emits red non-stopping EventType.LOG(level='error'), never EventType.ERROR.
3. Unknown metadata -> remains VISION_UNKNOWN (never guesses from model name).
4. Corrupted image -> caught as ImageDecodeError independent of Vision capability (and server decode 400 does not disable Vision).
5. Non-destructive API sanitization -> original image preserved in messages/journal for Resume with a Vision model.
6. Deterministic HTTP 400 -> fails fast without 5x20s retries.
7. Unverified visual checks -> recorded honestly in final JSON & Markdown reports (never faked as PASS).
"""
from __future__ import annotations
import json
import struct
import unittest
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from lapo.adapters.strata_adapter import NonRetryableAPIError, StrataAdapter
from lapo.config import RuntimeConfig
from lapo.core.file_lock_manager import FileLockManager
from lapo.core.multimodal import (
    VISION_AVAILABLE,
    VISION_UNAVAILABLE,
    VISION_UNKNOWN,
    ImageDecodeError,
    encode_image_for_vision,
    has_image_attachments,
    sanitize_messages_for_text_only,
)
from lapo.core.orchestrator import ProjectOrchestrator
from lapo.core.orchestrator_session import finalize_session_reports
from lapo.core.verification_manager import VerificationManager
from lapo.events import EventBus, EventType
from lapo.tools.workspace_tools import WorkspaceTools
def _make_valid_png(w: int = 16, h: int = 16) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + (b"\x10\x80\xf0" * w) for _ in range(h))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )
def _make_broken_idat_png(w: int = 16, h: int = 16) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", b"not-a-valid-zlib-stream-broken-bytes")
        + chunk(b"IEND", b"")
    )
class _MockResponse:
    def __init__(self, status_code: int, body: dict | bytes, content_type: str = "application/json") -> None:
        self.status_code = status_code
        self.content = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        self.headers = {"Content-Type": content_type}
    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            import requests
            err = requests.exceptions.HTTPError(f"{self.status_code} Client Error")
            err.response = self
            raise err
    def __enter__(self):
        return self
    def __exit__(self, exc_type, exc, tb):
        return False
class TestV131VisionAndHttpReliability(unittest.TestCase):
    def test_1_detects_vision_available_from_props_and_models_metadata(self) -> None:
        cap1, src1 = StrataAdapter._extract_vision_from_metadata(
            {"modalities": {"vision": True}},
            None,
        )
        self.assertEqual(cap1, VISION_AVAILABLE)
        self.assertEqual(src1, "props.modalities.vision")
        cap2, src2 = StrataAdapter._extract_vision_from_metadata(
            None,
            {"id": "qwen3.8-flash", "architecture": {"input_modalities": ["text", "image"]}},
        )
        self.assertEqual(cap2, VISION_AVAILABLE)
        self.assertEqual(src2, "models.architecture.input_modalities")
    def test_2_detects_text_only_and_never_guesses_unknown_from_model_name(self) -> None:
        cap_text, src_text = StrataAdapter._extract_vision_from_metadata(
            {"modalities": {"vision": False}},
            {"id": "qwen3-vl-vision-pro"},  # name says vision, metadata says False -> trust metadata!
        )
        self.assertEqual(cap_text, VISION_UNAVAILABLE)
        self.assertEqual(src_text, "props.modalities.vision")
        cap_models_text, _ = StrataAdapter._extract_vision_from_metadata(
            None,
            {"id": "gpt-4o-vision", "architecture": {"input_modalities": ["text"]}},
        )
        self.assertEqual(cap_models_text, VISION_UNAVAILABLE)
        # OpenAI-compatible server with no modality metadata -> MUST stay VISION_UNKNOWN (no name heuristic)
        cap_unk, src_unk = StrataAdapter._extract_vision_from_metadata(
            {"n_ctx": 32768},
            {"id": "qwen-vl-72b-instruct"},
        )
        self.assertEqual(cap_unk, VISION_UNKNOWN)
        self.assertIsNone(src_unk)
    def test_3_corrupted_image_rejected_locally_independent_of_vision(self) -> None:
        with TemporaryDirectory() as td:
            ws = Path(td)
            broken = ws / "broken.png"
            broken.write_bytes(_make_broken_idat_png())
            not_png = ws / "fake.png"
            not_png.write_text("<html>not a png</html>", encoding="utf-8")
            with self.assertRaises(ImageDecodeError):
                encode_image_for_vision(broken)
            with self.assertRaises(ImageDecodeError):
                encode_image_for_vision(not_png)
            cfg = RuntimeConfig(workspace_dir=ws)
            cfg.ensure_orchestrator_dirs()
            bus = EventBus()
            tools = WorkspaceTools(
                cfg,
                FileLockManager(cfg, event_bus=bus),
                VerificationManager(cfg, event_bus=bus),
                event_bus=bus,
                get_vision_capability=lambda: VISION_AVAILABLE,
            )
            res = json.loads(tools.execute("inspect_image", {"path": "broken.png"}))
            self.assertEqual(res.get("error_code"), "IMAGE_DECODE_ERROR")
            self.assertIs(res.get("verified"), False)
            self.assertEqual(tools.consume_pending_image_attachments(), [])
            evts = bus.drain()
            self.assertTrue(any(e.type == EventType.LOG and e.level == "error" and "IMAGE DECODE ERROR" in e.message for e in evts))
            self.assertFalse(any(e.type == EventType.ERROR for e in evts))
    def test_4_text_only_inspect_image_logs_red_non_stopping_and_never_fakes_pass(self) -> None:
        with TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "ui.png").write_bytes(_make_valid_png())
            cfg = RuntimeConfig(workspace_dir=ws)
            cfg.ensure_orchestrator_dirs()
            bus = EventBus()
            skipped: list[dict] = []
            tools = WorkspaceTools(
                cfg,
                FileLockManager(cfg, event_bus=bus),
                VerificationManager(cfg, event_bus=bus),
                event_bus=bus,
                get_vision_capability=lambda: VISION_UNAVAILABLE,
                on_visual_check_skipped=skipped.append,
            )
            res = json.loads(tools.execute("inspect_image", {"path": "ui.png", "question": "Check layout"}))
            self.assertEqual(res["status"], "vision_unavailable")
            self.assertIs(res["verified"], False)
            self.assertEqual(tools.consume_pending_image_attachments(), [])
            self.assertEqual(len(skipped), 1)
            self.assertEqual(skipped[0]["path"], "ui.png")
            evts = bus.drain()
            self.assertTrue(any(e.type == EventType.LOG and e.level == "error" and "VISION UNAVAILABLE" in e.message for e in evts))
            self.assertFalse(any(e.type == EventType.ERROR for e in evts))
    def test_5_non_destructive_sanitize_preserves_journal_images_for_vision_resume(self) -> None:
        original_messages = [
            {"role": "system", "content": "sys"},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Inspect this screenshot"},
                    {"type": "image_url", "image_url": {"url": "data:image/png;base64,iVBORw0KGgo="}},
                ],
            },
        ]
        sanitized, count = sanitize_messages_for_text_only(original_messages, reason="text-only model")
        self.assertEqual(count, 1)
        # Sanitized copy has no image_url
        self.assertFalse(has_image_attachments(sanitized))
        self.assertIn("VISION OMITTED", sanitized[1]["content"])
        # Original journal list STILL has the intact image_url for later Resume with Vision ON
        self.assertTrue(has_image_attachments(original_messages))
        self.assertEqual(original_messages[1]["content"][1]["image_url"]["url"], "data:image/png;base64,iVBORw0KGgo=")
    def test_6_adapter_http_400_classifications_and_no_blind_retries(self) -> None:
        with TemporaryDirectory() as td:
            ws = Path(td)
            cfg = RuntimeConfig(workspace_dir=ws, model_name="local-test", max_api_retries=5, retry_backoff_s=20)
            bus = EventBus()
            adapter = StrataAdapter(cfg, event_bus=bus)
            # 6a) Deterministic non-vision HTTP 400 -> fails in 1 call (NO 5x20s retry)
            calls_a = []
            def fake_post_bad(*args, **kwargs):
                calls_a.append(kwargs.get("json"))
                return _MockResponse(400, {"error": {"message": "invalid tool schema parameter"}})
            with patch("lapo.adapters.strata_adapter.requests.post", side_effect=fake_post_bad):
                with self.assertRaises(NonRetryableAPIError):
                    adapter.chat_completion(messages=[{"role": "user", "content": "hi"}], max_tokens=64, stream=False)
            self.assertEqual(len(calls_a), 1)
            # 6b) Unknown model rejects image with HTTP 400 -> switches to VISION_UNAVAILABLE, retries ONCE sanitized, keeps original messages intact
            adapter.vision_capability = VISION_UNKNOWN
            msgs_img = [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "Check render"},
                        {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
                    ],
                }
            ]
            calls_b = []
            def fake_post_vis_reject(*args, **kwargs):
                calls_b.append(kwargs["json"]["messages"])
                if len(calls_b) == 1:
                    return _MockResponse(400, {"error": {"message": "image input is not supported (mmproj not loaded)"}})
                return _MockResponse(
                    200,
                    {"choices": [{"message": {"role": "assistant", "content": "Proceeding without vision."}, "finish_reason": "stop"}]},
                )
            with patch("lapo.adapters.strata_adapter.requests.post", side_effect=fake_post_vis_reject):
                res = adapter.chat_completion(messages=msgs_img, max_tokens=64, stream=False)
            self.assertEqual(len(calls_b), 2)
            self.assertEqual(adapter.vision_capability, VISION_UNAVAILABLE)
            self.assertEqual(res.vision_stripped_images, 1)
            self.assertEqual(res.vision_fallback_reason, "vision_rejected")
            self.assertTrue(has_image_attachments(msgs_img))  # journal preserved!
            # 6c) Server returns "broken data stream" on a Vision-capable model -> does NOT mark model VISION_UNAVAILABLE!
            adapter.vision_capability = VISION_AVAILABLE
            calls_c = []
            def fake_post_decode_err(*args, **kwargs):
                calls_c.append(kwargs["json"]["messages"])
                if len(calls_c) == 1:
                    return _MockResponse(400, {"error": {"message": "the image could not be read (broken data stream when reading image file)"}})
                return _MockResponse(
                    200,
                    {"choices": [{"message": {"role": "assistant", "content": "Will regenerate broken PNG."}, "finish_reason": "stop"}]},
                )
            with patch("lapo.adapters.strata_adapter.requests.post", side_effect=fake_post_decode_err):
                res_dec = adapter.chat_completion(messages=msgs_img, max_tokens=64, stream=False)
            self.assertEqual(len(calls_c), 2)
            self.assertEqual(adapter.vision_capability, VISION_AVAILABLE)
            self.assertEqual(res_dec.vision_fallback_reason, "image_decode_error")
    def test_7_final_report_records_unverified_visual_tasks(self) -> None:
        with TemporaryDirectory() as td:
            ws = Path(td)
            cfg = RuntimeConfig(workspace_dir=ws, model_name="text-only-model")
            cfg.ensure_orchestrator_dirs()
            orch = ProjectOrchestrator(cfg)
            orch.phase_manager.create_plan([{"name": "P1", "prompt": "Build UI", "verification_commands": []}])
            orch.adapter.vision_capability = VISION_UNAVAILABLE
            orch.adapter.vision_source = "props.modalities.vision"
            orch.record_unverified_visual_task(
                {"source": "workspace", "path": "shots/home.png", "question": "Check spacing", "reason": "vision_unavailable"}
            )
            orch._project_finished = True
            with patch.object(orch.adapter, "fetch_strata_metrics", return_value=None):
                outcome = finalize_session_reports(orch)
            self.assertEqual(outcome["report"]["runtime_capabilities"]["vision"], VISION_UNAVAILABLE)
            self.assertEqual(len(outcome["report"]["unverified_visual_tasks"]), 1)
            self.assertIn("Unverified Visual Checks", outcome["report_markdown"])
            self.assertIn("shots/home.png", outcome["report_markdown"])
if __name__ == "__main__":
    unittest.main()