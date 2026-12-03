"""
Dual-protocol extractors for local LLMs:
1. `<file path="...">...</file>` and fenced ` ```lang file="..." ` inline file blocks
   to prevent JSON string-escaping truncation on long source files.
2. Strictly delimited `<tool_call>{...}</tool_call>` fallback for models without native tool calls.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Dict, List


@dataclass
class ExtractedFileBlock:
    path: str
    content: str
    format_kind: str  # "xml_file" | "fenced_file"
    allow_shrink: bool = False
    allow_full_rewrite: bool = False
    rewrite_reason: str = ""


@dataclass
class ExtractedToolCall:
    name: str
    arguments: Dict[str, Any]
    raw_json: str


_XML_FILE_PATTERN = re.compile(
    r"<file\s+([^>\n]+?)>\s*\n?(.*?)\n?</file>",
    re.DOTALL,
)

_ATTR_PATH_RE = re.compile(r"""\bpath\s*=\s*["']([^"']+)["']""")
_ATTR_SHRINK_RE = re.compile(r"""\ballow_shrink\s*=\s*["']?(true|1|yes)["']?""", re.IGNORECASE)
_ATTR_FULL_REWRITE_RE = re.compile(r"""\ballow_full_rewrite\s*=\s*["']?(true|1|yes)["']?""", re.IGNORECASE)
_ATTR_REWRITE_REASON_RE = re.compile(r"""\brewrite_reason\s*=\s*["']([^"']+)["']""", re.IGNORECASE)

_FENCE_FILE_PATTERN = re.compile(
    r"```[A-Za-z0-9_+\-\.]*\s+((?:file|path)=[\"']([^\"']+)[\"'][^\n]*)\n(.*?)```",
    re.DOTALL,
)

_TEXT_TOOL_CALL_PATTERN = re.compile(
    r"<tool_call>\s*(\{.*?\})\s*</tool_call>",
    re.DOTALL,
)


_INLINE_PLACEHOLDER_BODIES = {
    "...",
    "...code...",
    "...full code...",
    "...content...",
}


def _is_inline_code_reference(text: str, start: int, end: int) -> bool:
    return start > 0 and end < len(text) and text[start - 1] == "`" and text[end] == "`"


def extract_inline_file_blocks(text: str) -> List[ExtractedFileBlock]:
    """
    Extract inline file blocks without double-matching code fences nested inside `<file>` tags.
    Ignores empty/zero-byte blocks, self-closing tags, placeholder snippets, and inline-code prose mentions.
    """
    if not text:
        return []

    blocks: List[ExtractedFileBlock] = []
    consumed_spans: List[tuple[int, int]] = []

    for match in _XML_FILE_PATTERN.finditer(text):
        attr_str = match.group(1)
        if attr_str.rstrip().endswith("/"):
            continue
        if _is_inline_code_reference(text, match.start(), match.end()):
            continue
        path_match = _ATTR_PATH_RE.search(attr_str)
        if not path_match:
            continue
        rel_path = path_match.group(1).strip()
        body = match.group(2)
        body_stripped = body.strip()
        if not body_stripped or body_stripped.lower() in _INLINE_PLACEHOLDER_BODIES:
            continue
        allow_shrink = bool(_ATTR_SHRINK_RE.search(attr_str))
        allow_full_rewrite = bool(_ATTR_FULL_REWRITE_RE.search(attr_str))
        rr_match = _ATTR_REWRITE_REASON_RE.search(attr_str)
        rewrite_reason = rr_match.group(1).strip() if rr_match else ""
        if rel_path:
            blocks.append(
                ExtractedFileBlock(
                    path=rel_path,
                    content=body,
                    format_kind="xml_file",
                    allow_shrink=allow_shrink,
                    allow_full_rewrite=allow_full_rewrite,
                    rewrite_reason=rewrite_reason,
                )
            )
            consumed_spans.append(match.span())

    def _overlaps(start: int, end: int) -> bool:
        return any(not (end <= s or start >= e) for s, e in consumed_spans)

    for match in _FENCE_FILE_PATTERN.finditer(text):
        if _overlaps(match.start(), match.end()):
            continue
        header_attrs = match.group(1)
        rel_path = match.group(2).strip()
        body = match.group(3)
        if not body.strip():
            continue
        allow_shrink = bool(_ATTR_SHRINK_RE.search(header_attrs))
        allow_full_rewrite = bool(_ATTR_FULL_REWRITE_RE.search(header_attrs))
        rr_match = _ATTR_REWRITE_REASON_RE.search(header_attrs)
        rewrite_reason = rr_match.group(1).strip() if rr_match else ""
        if rel_path:
            blocks.append(
                ExtractedFileBlock(
                    path=rel_path,
                    content=body,
                    format_kind="fenced_file",
                    allow_shrink=allow_shrink,
                    allow_full_rewrite=allow_full_rewrite,
                    rewrite_reason=rewrite_reason,
                )
            )

    return blocks


def extract_text_tool_calls(text: str) -> List[ExtractedToolCall]:
    """
    Strictly parse `<tool_call>{"name": "...", "arguments": {...}}</tool_call>` blocks.
    Arbitrary prose or malformed JSON is NEVER executed.
    """
    if not text or "<tool_call>" not in text:
        return []

    parsed_calls: List[ExtractedToolCall] = []
    for match in _TEXT_TOOL_CALL_PATTERN.finditer(text):
        raw = match.group(1).strip()
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError:
            continue

        if not isinstance(obj, dict):
            continue
        name = obj.get("name")
        args = obj.get("arguments", {})
        if isinstance(name, str) and name.strip() and isinstance(args, dict):
            parsed_calls.append(
                ExtractedToolCall(
                    name=name.strip(),
                    arguments=args,
                    raw_json=raw,
                )
            )

    return parsed_calls