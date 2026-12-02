"""
Multimodal / Vision helpers for LAPO:
- Vision capability state constants (available / unavailable / unknown)
- Safe local image validation & encoding (optional Pillow full `load()` decode + stdlib magic/PNG IDAT fallback)
- Non-destructive API payload sanitization for text-only models (preserves original images in journal.json for Resume)
- Multimodal-safe text extraction, suffix appending, and automatic post-view base64 compaction
"""
from __future__ import annotations
import base64
import copy
import hashlib
import io
import struct
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
VISION_AVAILABLE = "available"
VISION_UNAVAILABLE = "unavailable"
VISION_UNKNOWN = "unknown"
SUPPORTED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
MIME_BY_EXT: Dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
    ".gif": "image/gif",
}
MAX_IMAGE_FILE_BYTES = 12 * 1024 * 1024
DEFAULT_VISION_MAX_DIM = 1280
class ImageDecodeError(ValueError):
    """Raised when an image file is corrupted, truncated, or fails pixel-stream decoding."""
def _probe_png_dimensions(raw: bytes) -> Tuple[Optional[int], Optional[int]]:
    if len(raw) >= 24 and raw[:8] == b"\x89PNG\r\n\x1a\n" and raw[12:16] == b"IHDR":
        w, h = struct.unpack(">II", raw[16:24])
        return int(w), int(h)
    return None, None
def _validate_png_chunks(raw: bytes, filename: str) -> None:
    if len(raw) < 33 or raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[12:16] != b"IHDR":
        raise ImageDecodeError(f"Invalid PNG header in '{filename}'.")
    w, h = struct.unpack(">II", raw[16:24])
    if w <= 0 or h <= 0:
        raise ImageDecodeError(f"Invalid PNG dimensions ({w}x{h}) in '{filename}'.")
    pos = 8
    idat_parts: List[bytes] = []
    saw_iend = False
    n = len(raw)
    while pos + 12 <= n:
        length = struct.unpack(">I", raw[pos:pos + 4])[0]
        ctype = raw[pos + 4:pos + 8]
        data_start = pos + 8
        data_end = data_start + length
        crc_end = data_end + 4
        if crc_end > n:
            raise ImageDecodeError(f"Truncated PNG chunk '{ctype!r}' in '{filename}'.")
        if ctype == b"IDAT":
            idat_parts.append(raw[data_start:data_end])
        elif ctype == b"IEND":
            saw_iend = True
            break
        pos = crc_end
    if not saw_iend:
        raise ImageDecodeError(f"Truncated PNG stream (missing IEND) in '{filename}'.")
    if not idat_parts:
        raise ImageDecodeError(f"PNG file '{filename}' contains no IDAT image data.")
    try:
        zlib.decompress(b"".join(idat_parts))
    except zlib.error as err:
        raise ImageDecodeError(f"Broken PNG data stream in '{filename}': {err}") from err
def validate_image_bytes(raw: bytes, ext: str, filename: str = "image") -> None:
    """Fast stdlib header/stream validation so broken images are caught even without Pillow installed."""
    if not raw:
        raise ImageDecodeError(f"Image file is empty: '{filename}'.")
    if ext == ".png":
        _validate_png_chunks(raw, filename)
    elif ext in (".jpg", ".jpeg"):
        if len(raw) < 4 or raw[:3] != b"\xff\xd8\xff":
            raise ImageDecodeError(f"Invalid JPEG header in '{filename}'.")
        if b"\xff\xd9" not in raw:
            raise ImageDecodeError(f"Truncated JPEG stream (missing EOI marker) in '{filename}'.")
    elif ext == ".gif":
        if len(raw) < 10 or raw[:6] not in (b"GIF87a", b"GIF89a"):
            raise ImageDecodeError(f"Invalid GIF header in '{filename}'.")
    elif ext == ".bmp":
        if len(raw) < 26 or raw[:2] != b"BM":
            raise ImageDecodeError(f"Invalid BMP header in '{filename}'.")
    elif ext == ".webp":
        if len(raw) < 12 or raw[:4] != b"RIFF" or raw[8:12] != b"WEBP":
            raise ImageDecodeError(f"Invalid WEBP header in '{filename}'.")
def encode_image_for_vision(
    target: Path,
    *,
    max_dim: int = DEFAULT_VISION_MAX_DIM,
) -> Dict[str, Any]:
    """Validate, decode-check, and encode a local image into an OpenAI/Strata-compatible data URL."""
    ext = target.suffix.lower()
    if ext not in SUPPORTED_IMAGE_EXTENSIONS:
        raise ValueError(
            f"Unsupported image format '{ext or '(none)'}'. "
            f"Supported formats: {', '.join(sorted(SUPPORTED_IMAGE_EXTENSIONS))}."
        )
    size_bytes = target.stat().st_size
    if size_bytes <= 0:
        raise ImageDecodeError(f"Image file is empty: {target.name}")
    if size_bytes > MAX_IMAGE_FILE_BYTES:
        raise ValueError(
            f"Image file too large ({size_bytes:,} bytes; limit is {MAX_IMAGE_FILE_BYTES:,} bytes)."
        )
    clamped_dim = max(256, min(2048, int(max_dim or DEFAULT_VISION_MAX_DIM)))
    raw = target.read_bytes()
    file_sha256 = hashlib.sha256(raw).hexdigest()
    # Always run stdlib format/stream check first (works even without Pillow)
    validate_image_bytes(raw, ext, target.name)
    orig_w, orig_h = _probe_png_dimensions(raw)
    width, height = orig_w, orig_h
    mime = MIME_BY_EXT[ext]
    out_bytes = raw
    resized = False
    decoded_with_pillow = False
    try:
        from PIL import Image, ImageOps  # type: ignore
    except ImportError:
        Image = None  # type: ignore
        ImageOps = None  # type: ignore
    if Image is not None:
        try:
            with Image.open(io.BytesIO(raw)) as img:
                # Full pixel decode via load() catches broken/truncated streams that verify() misses
                img.load()
                decoded_with_pillow = True
                img = ImageOps.exif_transpose(img)
                orig_w, orig_h = img.size
                width, height = orig_w, orig_h
                needs_resize = max(width, height) > clamped_dim
                needs_convert = ext not in (".png", ".jpg", ".jpeg")
                if needs_resize:
                    img.thumbnail((clamped_dim, clamped_dim), Image.Resampling.LANCZOS)
                    width, height = img.size
                    resized = True
                if resized or needs_convert:
                    buf = io.BytesIO()
                    has_alpha = img.mode in ("RGBA", "LA") or ("transparency" in img.info)
                    if has_alpha:
                        if img.mode != "RGBA":
                            img = img.convert("RGBA")
                        img.save(buf, format="PNG", optimize=True)
                        mime = "image/png"
                    else:
                        if img.mode != "RGB":
                            img = img.convert("RGB")
                        img.save(buf, format="JPEG", quality=88, optimize=True)
                        mime = "image/jpeg"
                    out_bytes = buf.getvalue()
        except Exception as err:
            raise ImageDecodeError(
                f"Corrupted or unreadable image '{target.name}' (Pillow decode failed): {err}"
            ) from err
    b64 = base64.b64encode(out_bytes).decode("ascii")
    return {
        "data_url": f"data:{mime};base64,{b64}",
        "mime_type": mime,
        "width": width,
        "height": height,
        "orig_width": orig_w,
        "orig_height": orig_h,
        "source_bytes": size_bytes,
        "encoded_bytes": len(out_bytes),
        "resized": resized,
        "sha256": file_sha256,
        "decoded_with_pillow": decoded_with_pillow,
    }
def content_to_plain_text(content: Any) -> str:
    """Safely convert either a string or OpenAI multimodal content list into plain text."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: List[str] = []
        for item in content:
            if isinstance(item, dict):
                itype = item.get("type")
                if itype == "text":
                    txt = str(item.get("text") or "")
                    if txt:
                        parts.append(txt)
                elif itype == "image_url":
                    parts.append("[attached image]")
            elif isinstance(item, str) and item:
                parts.append(item)
        return "\n".join(parts)
    return str(content)
def append_text_to_message_content(
    msg: Dict[str, Any],
    suffix: str,
    *,
    rstrip_existing: bool = False,
    sep: str = "",
) -> None:
    """Append text safely to a message whose `content` may be a string or a multimodal list."""
    cur = msg.get("content")
    if isinstance(cur, list):
        for item in reversed(cur):
            if isinstance(item, dict) and item.get("type") == "text":
                base = str(item.get("text") or "")
                if rstrip_existing:
                    base = base.rstrip()
                item["text"] = f"{base}{sep}{suffix}"
                return
        cur.append({"type": "text", "text": suffix})
        return
    base = str(cur or "")
    if rstrip_existing:
        base = base.rstrip()
    msg["content"] = f"{base}{sep}{suffix}"
def _has_image_url_part(content: Any) -> bool:
    if not isinstance(content, list):
        return False
    return any(isinstance(p, dict) and p.get("type") == "image_url" for p in content)
def has_image_attachments(messages: List[Dict[str, Any]]) -> bool:
    """Return True if any message in the list contains an OpenAI `image_url` part."""
    return any(_has_image_url_part(m.get("content")) for m in messages if isinstance(m, dict))
def sanitize_messages_for_text_only(
    messages: List[Dict[str, Any]],
    *,
    reason: str = "Active model does not support vision input.",
) -> Tuple[List[Dict[str, Any]], int]:
    """
    Create a NON-DESTRUCTIVE copy of `messages` for API submission with all `image_url`
    blocks replaced by an explicit text notice.
    Original `messages` (and journal.json) remain untouched so resuming later with a
    vision-capable model still retains the original images.
    """
    sanitized: List[Dict[str, Any]] = []
    stripped_images = 0
    for msg in messages:
        if not isinstance(msg, dict):
            sanitized.append(msg)
            continue
        content = msg.get("content")
        if not _has_image_url_part(content):
            sanitized.append(msg)
            continue
        msg_copy = copy.deepcopy(msg)
        text_parts: List[str] = []
        img_count = 0
        for part in msg_copy.get("content") or []:
            if not isinstance(part, dict):
                continue
            ptype = part.get("type")
            if ptype == "text":
                t = str(part.get("text") or "")
                if t:
                    text_parts.append(t)
            elif ptype == "image_url":
                img_count += 1
        stripped_images += img_count
        notice = (
            f"[VISION OMITTED FOR API REQUEST: {img_count} attached image(s) were NOT sent "
            f"({reason}). Visual verification for these image(s) was NOT performed — do NOT "
            "claim visual checks passed. Proceed with remaining non-visual tasks.]"
        )
        text_parts.append(notice)
        msg_copy["content"] = "\n\n".join(text_parts)
        sanitized.append(msg_copy)
    return sanitized, stripped_images
def compact_viewed_image_messages(messages: List[Dict[str, Any]]) -> Tuple[int, int]:
    """
    Collapse base64 `image_url` payloads in earlier multimodal messages once an assistant
    reply has already been recorded after them. Leaves unviewed images intact.
    Returns `(compacted_message_count, chars_saved)`.
    """
    last_assistant_idx = -1
    for i, m in enumerate(messages):
        if m.get("role") == "assistant":
            last_assistant_idx = i
    if last_assistant_idx <= 0:
        return 0, 0
    compacted = 0
    chars_saved = 0
    for i in range(last_assistant_idx):
        msg = messages[i]
        content = msg.get("content")
        if not _has_image_url_part(content):
            continue
        orig_chars = 0
        text_parts: List[str] = []
        img_count = 0
        for part in content:
            if not isinstance(part, dict):
                continue
            ptype = part.get("type")
            if ptype == "text":
                t = str(part.get("text") or "")
                orig_chars += len(t)
                if t:
                    text_parts.append(t)
            elif ptype == "image_url":
                img_count += 1
                url_val = str((part.get("image_url") or {}).get("url") or "")
                orig_chars += len(url_val)
        receipt = (
            f"[ORCHESTRATOR VISION COMPACTED: {img_count} attached image(s) from this turn were "
            "already viewed by the model; base64 data removed from history to save context/disk. "
            "Call inspect_image again only if you need to re-examine the image.]"
        )
        text_parts.append(receipt)
        collapsed = "\n\n".join(text_parts)
        msg["content"] = collapsed
        compacted += 1
        chars_saved += max(0, orig_chars - len(collapsed))
    return compacted, chars_saved