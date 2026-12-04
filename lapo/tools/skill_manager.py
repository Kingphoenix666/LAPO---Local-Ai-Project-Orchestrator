"""
Read-only Skills directory listing and chunked file reader.
Extracted from `workspace_tools.py` to keep tool execution modular and maintainable.
Supports exact relative paths plus safe unique-filename fallback resolution inside `skills_root`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from lapo.config import RuntimeConfig
from lapo.tools.workspace_security import resolve_skills_path


def _validate_required_str_param(args: Any, param: str) -> Tuple[Optional[str], Optional[str]]:
    if not isinstance(args, dict) or param not in args or args.get(param) is None:
        return None, json.dumps(
            {
                "success": False,
                "error": "missing_required_parameter",
                "message": f"Missing required parameter '{param}'.",
                "parameter": param,
            },
            ensure_ascii=False,
        )
    raw_val = args.get(param)
    if not isinstance(raw_val, str):
        return None, json.dumps(
            {
                "success": False,
                "error": "invalid_parameter_type",
                "message": (
                    f"Invalid type for parameter '{param}': expected string, "
                    f"got {type(raw_val).__name__}."
                ),
                "parameter": param,
            },
            ensure_ascii=False,
        )
    if not raw_val.strip():
        return None, json.dumps(
            {
                "success": False,
                "error": "invalid_parameter_value",
                "message": f"Parameter '{param}' must be a non-empty string.",
                "parameter": param,
            },
            ensure_ascii=False,
        )
    return raw_val, None
class SkillManager:
    """Handles `list_skills` and `read_skill` safely within the configured read-only skills directory."""

    def __init__(
        self,
        config: RuntimeConfig,
        get_skills_root: Callable[[], Optional[Path]],
    ) -> None:
        self.config = config
        self._get_skills_root = get_skills_root

    def resolve_path(self, rel_path: str, allow_root: bool = False) -> Tuple[Path, str]:
        return resolve_skills_path(self._get_skills_root(), rel_path, allow_root=allow_root)

    def _find_matching_skill_files(self, skills_root: Path, rel_posix: str) -> List[Tuple[Path, str]]:
        """
        Safely scan `skills_root` for files matching a bare filename (e.g. `README.md`)
        or trailing relative path suffix (e.g. `subdir/README.md`).
        """
        norm = rel_posix.strip().replace("\\", "/").lstrip("./")
        if not norm:
            return []
        has_slash = "/" in norm
        matches: List[Tuple[Path, str]] = []
        skills_root_resolved = skills_root.resolve()

        for root_dir, dirnames, filenames in os.walk(skills_root_resolved):
            dirnames[:] = [d for d in sorted(dirnames) if not d.startswith(".")]
            root_path = Path(root_dir)
            for fname in sorted(filenames):
                if fname.startswith("."):
                    continue
                candidate = root_path / fname
                try:
                    cand_rel = candidate.resolve().relative_to(skills_root_resolved).as_posix()
                except Exception:
                    continue
                matched = (cand_rel == norm or cand_rel.endswith("/" + norm)) if has_slash else (fname == norm)
                if not matched:
                    continue
                try:
                    safe_target, safe_rel = resolve_skills_path(skills_root, cand_rel, allow_root=False)
                    if safe_target.is_file():
                        matches.append((safe_target, safe_rel))
                except Exception:
                    continue
        return matches

    def list_skills(self, args: Dict[str, Any]) -> str:
        raw_path = args.get("path", ".") if isinstance(args, dict) else "."
        if raw_path is None or (isinstance(raw_path, str) and not raw_path.strip()):
            raw_path = "."
        elif not isinstance(raw_path, str):
            return json.dumps(
                {
                    "success": False,
                    "error": "invalid_parameter_type",
                    "message": (
                        "Invalid type for parameter 'path': expected string, "
                        f"got {type(raw_path).__name__}."
                    ),
                    "parameter": "path",
                },
                ensure_ascii=False,
            )
        target, rel_posix = self.resolve_path(raw_path, allow_root=True)
        if not target.is_dir():
            return json.dumps({"error": f"Skills directory not found: {rel_posix}"}, ensure_ascii=False)

        entries = [
            f"{p.name}/" if p.is_dir() else p.name
            for p in sorted(target.iterdir())
            if not p.name.startswith(".")
        ]
        prefix = "" if rel_posix in (".", "") else f"{rel_posix}/"
        payload: Dict[str, Any] = {
            "skills_path": rel_posix,
            "entries": entries,
            "read_paths": [f"{prefix}{entry}" for entry in entries if not entry.endswith("/")],
        }
        return json.dumps(payload, ensure_ascii=False)

    def read_skill(self, args: Dict[str, Any]) -> str:
        path_arg, path_err = _validate_required_str_param(args, "path")
        if path_err is not None:
            return path_err
        target, rel_posix = self.resolve_path(path_arg, allow_root=False)
        if not target.is_file():
            skills_root = self._get_skills_root()
            if skills_root is not None and skills_root.is_dir():
                matches = self._find_matching_skill_files(skills_root, rel_posix)
                if len(matches) == 1:
                    target, rel_posix = matches[0]
                elif len(matches) > 1:
                    candidates = [m[1] for m in matches[:10]]
                    return json.dumps(
                        {
                            "error": (
                                f"Skill file not found: {rel_posix}. "
                                f"Multiple matching files exist; specify an exact path from 'candidates'."
                            ),
                            "candidates": candidates,
                        },
                        ensure_ascii=False,
                    )
                else:
                    return json.dumps({"error": f"Skill file not found: {rel_posix}"}, ensure_ascii=False)
            else:
                return json.dumps({"error": f"Skill file not found: {rel_posix}"}, ensure_ascii=False)

        raw_text = target.read_text(encoding="utf-8", errors="replace")
        lines = raw_text.splitlines(keepends=True)
        total_lines = len(lines)

        start_line = args.get("start_line")
        end_line = args.get("end_line")
        if start_line is not None and end_line is not None and int(end_line) < int(start_line):
            return json.dumps(
                {"error": f"Invalid line range: end_line ({end_line}) must be >= start_line ({start_line})."},
                ensure_ascii=False,
            )
        if total_lines == 0:
            return ""
        if start_line is not None or end_line is not None:
            s_idx = max(1, int(start_line or 1)) - 1
            if s_idx >= total_lines:
                return f"[END OF FILE: requested start_line={s_idx + 1} exceeds total_lines={total_lines}]"
            e_idx = int(end_line) if end_line is not None else total_lines
            out = "".join(lines[s_idx:e_idx])
        else:
            out = raw_text

        if len(out) > self.config.max_tool_output_chars:
            out = (
                out[: self.config.max_tool_output_chars]
                + f"\n...[TRUNCATED AT {self.config.max_tool_output_chars} CHARS | total_lines={total_lines} "
                f"— use read_skill('{rel_posix}', start_line=..., end_line=...) to read chunks]..."
            )
        return out