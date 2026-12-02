"""Focused regression tests for LAPO v1.3.2 Fix #2: Visual Evidence Integrity."""
from __future__ import annotations
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from lapo.core.verification_cache import VisualEvidenceStore, build_model_cache_identity
class TestV132VisualEvidenceIntegrity(unittest.TestCase):
    def test_model_identity_includes_sanitized_endpoint_and_strips_credentials(self) -> None:
        id1 = build_model_cache_identity(
            "http://user:secret_pass@127.0.0.1:47831/v1?api_key=TOPSECRET",
            "qwen3.8-vl",
            revision="r2",
            quantization="Q4_K_M",
        )
        self.assertNotIn("secret_pass", id1)
        self.assertNotIn("TOPSECRET", id1)
        self.assertNotIn("user", id1)
        self.assertIn("endpoint=http://127.0.0.1:47831/v1", id1)
        self.assertIn("model=qwen3.8-vl", id1)
        self.assertIn("rev=r2", id1)
        self.assertIn("quant=Q4_K_M", id1)
        id2 = build_model_cache_identity(
            "http://192.168.1.50:8080/v1",
            "qwen3.8-vl",
            revision="r2",
            quantization="Q4_K_M",
        )
        self.assertNotEqual(id1, id2)
    def test_orchestrator_source_never_uses_fallback_placeholder_for_visual_evidence(self) -> None:
        src = Path("lapo/core/orchestrator.py").read_text(encoding="utf-8")
        self.assertNotIn("Visual inspection completed.", src)
        self.assertIn("has_meaningful_text", src)
        self.assertIn("_current_visual_model_identity", src)
    def test_visual_evidence_store_isolates_by_endpoint_model_identity(self) -> None:
        with TemporaryDirectory() as td:
            store = VisualEvidenceStore(Path(td) / "visual_evidence.json")
            m1 = build_model_cache_identity("http://127.0.0.1:47831/v1", "qwen3.8-vl")
            m2 = build_model_cache_identity("http://127.0.0.1:8080/v1", "qwen3.8-vl")
            store.record(
                phase_id=1,
                source="workspace",
                path="ui.png",
                sha256="abc123",
                task="check layout",
                model_name=m1,
                summary="Layout looks clean and aligned.",
            )
            self.assertIsNotNone(store.lookup("abc123", "check layout", m1))
            self.assertIsNone(store.lookup("abc123", "check layout", m2))
if __name__ == "__main__":
    unittest.main()