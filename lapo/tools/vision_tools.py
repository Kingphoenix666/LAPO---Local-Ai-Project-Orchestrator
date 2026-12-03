"""
Vision & image inspection tool handler for WorkspaceTools.
Handles `inspect_image`, decode validation, vision-unavailable graceful degradation,
SHA-256 evidence cache reuse, and pending turn attachment queueing.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, Dict, List

from lapo.core.multimodal import (
    VISION_UNAVAILABLE,
    VISION_UNKNOWN,
    ImageDecodeError,
    encode_image_for_vision,
)
from lapo.events import EventType

if TYPE_CHECKING:
    from lapo.tools.workspace_tools import WorkspaceTools


class VisionTools:
    """Executes multimodal image inspection and manages pending image attachments."""

    def __init__(self, host: WorkspaceTools) -> None:
        self._host = host

    def consume_pending_image_attachments(self) -> List[Dict[str, Any]]:
        """Drain and return queued vision image attachments for the active turn."""
        items = list(self._host._pending_image_attachments)
        self._host._pending_image_attachments.clear()
        return items

    def handle_inspect_image(self, args: Dict[str, Any]) -> str:
        h = self._host
        rel_raw = str(args.get("path", "") or "").strip()
        if not rel_raw:
            return json.dumps({"error": "Image path cannot be empty."}, ensure_ascii=False)
        source = str(args.get("source") or "workspace").strip().lower()
        if source not in ("workspace", "skills"):
            return json.dumps(
                {"error": f"Invalid source '{source}'. Must be 'workspace' or 'skills'."},
                ensure_ascii=False,
            )
        if source == "skills":
            target, rel_posix = h._resolve_skills_path(rel_raw, allow_root=False)
        else:
            target, rel_posix = h._resolve_workspace_path(rel_raw, allow_root=False)
        if not target.is_file():
            hint = ""
            if source == "workspace" and h.skills_root is not None:
                try:
                    s_target, _ = h._resolve_skills_path(rel_raw, allow_root=False)
                    if s_target.is_file():
                        hint = " Found matching file in Skills directory; retry with source='skills'."
                except Exception:
                    pass
            return json.dumps(
                {"error": f"Image file not found in {source}: {rel_posix}.{hint}"},
                ensure_ascii=False,
            )

        max_dim = int(args.get("max_dim") or 1280)
        question = str(args.get("question") or "").strip()[:400]
        try:
            encoded = encode_image_for_vision(target, max_dim=max_dim)
        except ImageDecodeError as err:
            decode_entry = {
                "source": source,
                "path": rel_posix,
                "question": question,
                "sha256": "",
                "reason": "image_decode_error",
                "status": "unverified_image_decode_error",
                "detail": str(err)[:240],
            }
            if h._on_visual_check_skipped is not None:
                try:
                    h._on_visual_check_skipped(decode_entry)
                except Exception:
                    pass
            h.events.emit(
                EventType.LOG,
                f"[IMAGE DECODE ERROR] Failed to validate {source}:{rel_posix}: {err}",
                data={"source": source, "path": rel_posix, "error_kind": "image_decode_error"},
                level="error",
            )
            return json.dumps(
                {
                    "error": f"IMAGE_DECODE_ERROR: {err}",
                    "error_code": "IMAGE_DECODE_ERROR",
                    "verified": False,
                    "source": source,
                    "path": rel_posix,
                    "note": "Image file is corrupted or unreadable and was NOT sent to the model. Fix/regenerate it before retrying.",
                },
                ensure_ascii=False,
            )
        except ValueError as err:
            return json.dumps({"error": str(err)}, ensure_ascii=False)

        vis_cap = str(h._get_vision_capability() or VISION_UNKNOWN)
        if vis_cap == VISION_UNAVAILABLE:
            entry = {
                "source": source,
                "path": rel_posix,
                "question": question,
                "sha256": encoded.get("sha256", ""),
                "reason": "vision_unavailable",
                "status": "unverified_vision_unavailable",
            }
            if h._on_visual_check_skipped is not None:
                try:
                    h._on_visual_check_skipped(entry)
                except Exception:
                    pass
            h.events.emit(
                EventType.LOG,
                f"[VISION UNAVAILABLE] Skipped visual test for {source}:{rel_posix} because active model "
                "does not support vision. Continuing remaining phases without stopping.",
                data=entry,
                level="error",
            )
            return json.dumps(
                {
                    "status": "vision_unavailable",
                    "verified": False,
                    "source": source,
                    "path": rel_posix,
                    "sha256": encoded.get("sha256", ""),
                    "width": encoded["width"],
                    "height": encoded["height"],
                    "reason": "Active model does not support vision input.",
                    "note": (
                        "Visual inspection was SKIPPED and is NOT verified. Do NOT claim visual verification passed. "
                        "Continue completing non-visual tasks and clearly mention this unverified visual check."
                    ),
                },
                ensure_ascii=False,
            )

        force_recheck = bool(args.get("force_recheck", False))
        model_id = str(h._get_model_name() or h.config.model_name or "")
        if not force_recheck and h._lookup_visual_evidence is not None and encoded.get("sha256"):
            prev_ev = h._lookup_visual_evidence(encoded["sha256"], question, model_id)
            if prev_ev is not None:
                h.events.emit(
                    EventType.LOG,
                    f"[VISION CACHE HIT] Reusing verified inspection for {source}:{rel_posix} "
                    f"(sha256={encoded['sha256'][:12]}, same task & model).",
                    level="info",
                )
                return json.dumps(
                    {
                        "status": "visual_evidence_reused",
                        "verified": True,
                        "source": source,
                        "path": rel_posix,
                        "sha256": encoded["sha256"],
                        "previous_phase_id": prev_ev.get("phase_id"),
                        "previous_summary": prev_ev.get("summary", ""),
                        "note": (
                            "This exact image (same SHA-256) was already visually inspected for the same task "
                            "by this model. Reusing previous evidence to save context; pass force_recheck=true "
                            "if you need a fresh visual pass."
                        ),
                    },
                    ensure_ascii=False,
                )

        attachment = {
            "source": source,
            "path": rel_posix,
            "question": question,
            "sha256": encoded.get("sha256", ""),
            "data_url": encoded["data_url"],
            "mime_type": encoded["mime_type"],
            "width": encoded["width"],
            "height": encoded["height"],
            "encoded_bytes": encoded["encoded_bytes"],
            "resized": encoded["resized"],
        }
        h._pending_image_attachments.append(attachment)
        if h._on_image_attached is not None:
            try:
                h._on_image_attached(attachment)
            except Exception:
                pass
        dim_lbl = f"{encoded['width']}x{encoded['height']}" if encoded["width"] and encoded["height"] else "raw"
        h.events.emit(
            EventType.LOG,
            f"[VISION] Attached {source}:{rel_posix} ({encoded['mime_type']}, {dim_lbl}, {encoded['encoded_bytes']:,} B)",
            level="info",
        )
        return json.dumps(
            {
                "status": "image_attached",
                "source": source,
                "path": rel_posix,
                "sha256": encoded.get("sha256", ""),
                "mime_type": encoded["mime_type"],
                "width": encoded["width"],
                "height": encoded["height"],
                "orig_width": encoded["orig_width"],
                "orig_height": encoded["orig_height"],
                "encoded_bytes": encoded["encoded_bytes"],
                "resized": encoded["resized"],
                "note": "Image attached in the immediate user message for direct visual inspection.",
            },
            ensure_ascii=False,
        )