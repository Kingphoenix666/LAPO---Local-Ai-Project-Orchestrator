"""Focused regression tests for LAPO v1.3.2 Fix #5: Strict Vision Metadata Matching."""
from __future__ import annotations
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from lapo.adapters.strata_adapter import StrataAdapter
from lapo.config import RuntimeConfig
from lapo.core.multimodal import VISION_AVAILABLE, VISION_UNKNOWN
class TestV132VisionMetadataMatching(unittest.TestCase):
    def test_mismatched_model_id_does_not_fallback_to_first_models_entry(self) -> None:
        with TemporaryDirectory() as td:
            cfg = RuntimeConfig(workspace_dir=Path(td), model_name="my-selected-model")
            adapter = StrataAdapter(cfg)
            api_models = {
                "other-vision-model": {
                    "id": "other-vision-model",
                    "architecture": {"input_modalities": ["text", "image"]},
                }
            }
            with (
                patch.object(adapter, "_safe_get_json", return_value=None),
                patch.object(adapter, "_query_api_models", return_value=(True, api_models, None)),
                patch.object(adapter, "count_tokens", return_value=(1, False)),
                patch.object(adapter, "_query_strata_cli_versions", return_value={}),
            ):
                insp = adapter.inspect_server()
            self.assertEqual(insp.vision_capability, VISION_UNKNOWN)
            self.assertEqual(adapter.vision_capability, VISION_UNKNOWN)
    def test_exact_matching_model_id_uses_models_metadata(self) -> None:
        with TemporaryDirectory() as td:
            cfg = RuntimeConfig(workspace_dir=Path(td), model_name="my-selected-model")
            adapter = StrataAdapter(cfg)
            api_models = {
                "other-text-model": {"id": "other-text-model", "architecture": {"input_modalities": ["text"]}},
                "my-selected-model": {"id": "my-selected-model", "architecture": {"input_modalities": ["text", "image"]}},
            }
            with (
                patch.object(adapter, "_safe_get_json", return_value=None),
                patch.object(adapter, "_query_api_models", return_value=(True, api_models, None)),
                patch.object(adapter, "count_tokens", return_value=(1, False)),
                patch.object(adapter, "_query_strata_cli_versions", return_value={}),
            ):
                insp = adapter.inspect_server()
            self.assertEqual(insp.vision_capability, VISION_AVAILABLE)
if __name__ == "__main__":
    unittest.main()