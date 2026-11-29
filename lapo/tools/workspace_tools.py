"""
Confined, lock-aware Workspace & read-only Skills tool executor.
Shared identically by GUI and CLI sessions.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from lapo.config import RuntimeConfig
from lapo.events import EventBus, EventType
from lapo.models import atomic_write_text
from lapo.tools.inline_file_writer import extract_inline_file_blocks


PROTECTED_ROOT_NAMES = {".orchestrator", ".git"}
IGNORED_DIR_NAMES = {"node_modules", ".git", ".orchestrator", "__pycache__", ".venv", "venv", "dist", "build"}
PLACEHOLDER_MAX_CHARS = 100
PLACEHOLDER_MARKERS = ("export {};", "TODO", "Pending phase implementation", "pass")
SHRINK_GUARD_MIN_EXISTING_BYTES = 4096
SHRINK_GUARD_MAX_DROP_RATIO = 0.45  # Block >45% size drop on files >=4KB unless allow_shrink=True
COMPACTION_STUB_PREFIX = "[compacted from history:"
COMPACTION_STUB_PREFIXES = (
    "[ORCHESTRATOR COMPACTED",
    "[compacted from history:",
)
_COMPACTION_STUB_RECEIPT_RE = re.compile(
    r"\[(?:ORCHESTRATOR COMPACTED(?:\s*\(compacted from history\))?|compacted from history):.*?"
    r"(?:ALREADY\s+(?:sent\s*&\s*)?written(?:\s+intact)?\s+to\s+disk|NEVER\s+copy,\s*echo,\s*or\s+imitate)",
    re.IGNORECASE | re.DOTALL,
)
_TERMINAL_LOG_NAME_RE = re.compile(r"^terminal_[A-Za-z0-9_.-]+\.log$")


TOOLS_SCHEMA: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "list_dir",
            "description": "List files and subdirectories inside a relative workspace directory.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string", "description": "Relative path, e.g. '.' or 'src'."}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a workspace file (optionally bounded by 1-based start_line and end_line).",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "start_line": {"type": "integer", "minimum": 1},
                    "end_line": {"type": "integer", "minimum": 1},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_text",
            "description": "Search workspace text files using plain-text or optional regex query.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "path": {"type": "string", "description": "Optional relative file or subfolder (default '.')."},
                    "is_regex": {"type": "boolean", "description": "Treat query as regular expression."},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": (
                "Create a new file (or overwrite an unlocked file after reading it). "
                "For large multi-line files (>80 lines), you may instead emit "
                '<file path="relative/path.ext">...full code...</file> directly in your assistant response '
                "to avoid JSON escaping truncation. Overwriting an existing file (>=4KB) with >45% smaller content "
                "is blocked by Shrink Guard unless allow_shrink=true is explicitly set."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                    "allow_shrink": {
                        "type": "boolean",
                        "description": "Set true only when intentionally shrinking an existing file (>=4KB) by >45%.",
                    },
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "patch_file",
            "description": "Apply a targeted snippet replacement inside an existing unlocked file.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "target_snippet": {"type": "string"},
                    "replacement_snippet": {"type": "string"},
                },
                "required": ["path", "target_snippet", "replacement_snippet"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_file",
            "description": (
                "Safely delete an unlocked temporary or obsolete file inside the workspace. "
                "Automatically creates a backup before deletion. Locked files and directories are rejected."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Relative path of the unlocked file to delete."},
                    "reason": {"type": "string", "description": "Brief reason for deleting this file."},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_backups",
            "description": (
                "List automatic file backups created by LAPO before overwrites, patches, or deletions. "
                "Optionally filter by relative workspace file path."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Optional relative workspace path to filter backups for that file.",
                    }
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "restore_backup",
            "description": (
                "Safely restore an unlocked workspace file from a LAPO backup created earlier. "
                "Use backup_name returned by write_file/patch_file/delete_file or list_backups."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Relative workspace path of the file to restore."},
                    "backup_name": {"type": "string", "description": "Exact backup filename from LAPO backups."},
                },
                "required": ["path", "backup_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_skills",
            "description": "List reference skill/guideline files inside the read-only Skills directory.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Optional relative path inside Skills dir."}
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_skill",
            "description": (
                "Read a reference file from the read-only Skills directory "
                "(optionally bounded by 1-based start_line and end_line for large files)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "start_line": {"type": "integer", "minimum": 1},
                    "end_line": {"type": "integer", "minimum": 1},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "lock_file",
            "description": "Register a stable phase output file as a candidate for locking upon phase verification.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_checks",
            "description": "Run the active phase's configured verification commands.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_terminal",
            "description": "Run a single user-allowlisted verification command (strictly shell=False).",
            "parameters": {
                "type": "object",
                "properties": {"command": {"type": "string"}},
                "required": ["command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "complete_phase",
            "description": "Request phase completion and verification gate acceptance from the Orchestrator.",
            "parameters": {
                "type": "object",
                "properties": {
                    "summary": {"type": "string"},
                    "files_to_lock": {"type": "array", "items": {"type": "string"}},
                    "file_dependencies": {
                        "type": "object",
                        "additionalProperties": {"type": "array", "items": {"type": "string"}},
                    },
                    "resolved_request_ids": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["summary"],
            },
        },
    },
]


class WorkspaceTools:
    """
    Executes model tool calls and inline `<file>` writes with strict security,
    backup creation, file-lock enforcement, and dependency read tracking.
    """

    def __init__(
        self,
        config: RuntimeConfig,
        lock_manager: Any,
        verification_manager: Any,
        event_bus: Optional[EventBus] = None,
        get_active_phase_id: Optional[Callable[[], int]] = None,
        get_active_verification_commands: Optional[Callable[[], List[str]]] = None,
        on_file_modified: Optional[Callable[[str], None]] = None,
        on_complete_phase: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None,
    ) -> None:
        self.config = config
        self.workspace_root = config.workspace_dir.resolve()
        self.skills_root = config.skills_dir.resolve() if config.skills_dir else None
        self.lock_manager = lock_manager
        self.verification_manager = verification_manager
        self.events = event_bus or EventBus()

        self._get_active_phase_id = get_active_phase_id or (lambda: 1)
        self._get_active_verification_commands = get_active_verification_commands or (lambda: [])
        self._on_file_modified = on_file_modified
        self._on_complete_phase = on_complete_phase

        self.compaction_lock: bool = False
        self.compaction_signal_text: str = ""

    # ------------------------------------------------------------------
    # Path Confinement & Security Helpers
    # ------------------------------------------------------------------
    def _check_no_symlink_escape(self, base: Path, candidate: Path) -> None:
        """Walk every ancestor from base to candidate and reject symlinks escaping base."""
        cur = base
        try:
            rel_parts = candidate.relative_to(base).parts
        except ValueError:
            raise PermissionError("Path escapes allowed root directory.")

        for part in rel_parts:
            cur = cur / part
            if cur.is_symlink():
                resolved_link = cur.resolve()
                try:
                    resolved_link.relative_to(base)
                except ValueError:
                    raise PermissionError(f"Symlink escape blocked: '{part}' points outside root.")

    def _resolve_workspace_path(self, rel_path: str, allow_root: bool = False) -> Tuple[Path, str]:
        raw = (rel_path or "").strip()
        if not raw or "\x00" in raw:
            raise PermissionError("Empty or invalid file path.")

        # Normalize Windows/POSIX separators
        candidate = self.workspace_root / raw
        resolved = candidate.resolve()

        try:
            rel = resolved.relative_to(self.workspace_root)
        except ValueError:
            raise PermissionError(f"Path traversal blocked: '{rel_path}' resolves outside workspace.")

        self._check_no_symlink_escape(self.workspace_root, candidate)

        rel_posix = rel.as_posix()
        if rel_posix == ".":
            if allow_root:
                return resolved, "."
            raise PermissionError("Operation requires a file or subdirectory path, not workspace root.")

        top_part = rel.parts[0]
        if top_part in PROTECTED_ROOT_NAMES:
            raise PermissionError(
                f"Access denied: '{top_part}' is a protected internal directory off-limits to model tools."
            )

        if rel.name == "user_request.json" or rel.name.startswith("readed_user_request_"):
            raise PermissionError(
                "Access denied: Live user request control files cannot be accessed directly by model tools."
            )

        return resolved, rel_posix

    def _resolve_skills_path(self, rel_path: str, allow_root: bool = False) -> Tuple[Path, str]:
        if not self.skills_root or not self.skills_root.is_dir():
            raise FileNotFoundError("No Skills directory is configured for this project.")

        raw = (rel_path or ".").strip()
        if "\x00" in raw:
            raise PermissionError("Invalid skills path.")

        candidate = self.skills_root / raw
        resolved = candidate.resolve()

        try:
            rel = resolved.relative_to(self.skills_root)
        except ValueError:
            raise PermissionError(f"Skills path traversal blocked: '{rel_path}'.")

        self._check_no_symlink_escape(self.skills_root, candidate)

        rel_posix = rel.as_posix()
        if rel_posix == "." and not allow_root:
            raise PermissionError("Specify a file inside the Skills directory.")
        return resolved, rel_posix

    def _resolve_readonly_terminal_log(self, rel_path: str) -> Optional[Tuple[Path, str]]:
        """Allow read-only access solely to LAPO-saved terminal logs in .orchestrator/logs/terminal_*.log."""
        norm = (rel_path or "").strip().replace("\\", "/")
        while norm.startswith("./"):
            norm = norm[2:]
        if not norm.startswith(".orchestrator/logs/terminal_"):
            return None
        logs_root = self.config.logs_dir.resolve()
        candidate = (self.workspace_root / norm)
        resolved = candidate.resolve()
        try:
            rel_to_logs = resolved.relative_to(logs_root)
        except ValueError:
            raise PermissionError("Terminal log path traversal blocked.")
        if len(rel_to_logs.parts) != 1 or not _TERMINAL_LOG_NAME_RE.fullmatch(rel_to_logs.parts[0]):
            raise PermissionError("Access denied: only terminal_*.log files may be read from .orchestrator/logs.")
        self._check_no_symlink_escape(logs_root, candidate)
        return resolved, f".orchestrator/logs/{rel_to_logs.parts[0]}"

    def _snapshot_locked_files(self) -> Dict[str, Tuple[Path, str, bytes]]:
        snap: Dict[str, Tuple[Path, str, bytes]] = {}
        if not hasattr(self.lock_manager, "list_locks_dicts"):
            return snap
        try:
            entries = self.lock_manager.list_locks_dicts() or []
        except Exception:
            return snap
        for item in entries:
            rel = str(item.get("path") or "").strip().replace("\\", "/")
            if not rel:
                continue
            p = (self.workspace_root / rel).resolve()
            try:
                p.relative_to(self.workspace_root)
            except ValueError:
                continue
            if p.is_file():
                try:
                    if p.stat().st_size <= self.config.max_file_size_bytes:
                        raw = p.read_bytes()
                        snap[rel] = (p, hashlib.sha256(raw).hexdigest(), raw)
                except Exception:
                    continue
        return snap

    def _verify_and_guard_locked_files(
        self,
        pre_snap: Dict[str, Tuple[Path, str, bytes]],
    ) -> Optional[Dict[str, Any]]:
        if not pre_snap:
            return None
        violated: List[Dict[str, Any]] = []
        auto_restore = bool(getattr(self.config, "auto_restore_locked_on_terminal", True))
        for rel, (path_obj, old_sha, old_bytes) in pre_snap.items():
            if not path_obj.is_file():
                new_sha = None
                status = "deleted"
                rogue_backup = None
            else:
                cur_bytes = path_obj.read_bytes()
                new_sha = hashlib.sha256(cur_bytes).hexdigest()
                if new_sha == old_sha:
                    continue
                status = "modified"
                rogue_backup = self._backup_existing_file(path_obj, f"terminal_violation__{rel}")
            restored = False
            if auto_restore:
                path_obj.parent.mkdir(parents=True, exist_ok=True)
                tmp_path = path_obj.with_name(f"{path_obj.name}.lapo_restore.tmp")
                tmp_path.write_bytes(old_bytes)
                os.replace(tmp_path, path_obj)
                restored = True
            violated.append(
                {
                    "path": rel,
                    "change": status,
                    "locked_sha256": old_sha,
                    "observed_sha256": new_sha,
                    "auto_restored": restored,
                    "mutated_copy_backup": rogue_backup,
                }
            )
        if not violated:
            return None
        names = [v["path"] for v in violated]
        action_msg = (
            "LAPO automatically restored them byte-for-byte to their locked state."
            if auto_restore
            else "Auto-restore is disabled; locked file integrity is now violated."
        )
        self.events.emit(
            EventType.LOG,
            f"[LOCK GUARD / run_terminal] Command altered locked file(s): {names}. {action_msg}",
            data={"violated": violated, "auto_restored": auto_restore},
            level="warning",
        )
        return {
            "locked_files_altered": violated,
            "auto_restored": auto_restore,
            "warning": (
                f"LOCKED_FILE_TERMINAL_SIDE_EFFECT: Command altered locked prior-phase file(s) {names}. "
                f"{action_msg} Do NOT re-run scripts that overwrite locked deliverables."
            ),
        }

    def _validate_content_safety(self, content: str) -> None:
        stripped = content.lstrip()
        if any(stripped.startswith(p) for p in COMPACTION_STUB_PREFIXES) or _COMPACTION_STUB_RECEIPT_RE.search(content):
            raise ValueError(
                "COMPACTION_STUB_BLOCKED: Refused to write LAPO history compaction placeholder text to disk. "
                "Do NOT copy or imitate '[ORCHESTRATOR COMPACTED ...]' or '[compacted from history: ...]' stubs "
                "into write_file or patch_file; provide the real file content instead."
            )
        encoded = content.encode("utf-8")
        if len(encoded) > self.config.max_file_size_bytes:
            raise ValueError(
                f"File exceeds configured size limit ({len(encoded)} > {self.config.max_file_size_bytes} bytes)."
            )

    def _is_placeholder_file(self, path: Path) -> bool:
        if not path.is_file():
            return False
        size = path.stat().st_size
        if size == 0:
            return True
        if size <= PLACEHOLDER_MAX_CHARS:
            text = path.read_text(encoding="utf-8", errors="replace").strip()
            if not text or any(marker in text for marker in PLACEHOLDER_MARKERS):
                return True
        return False

    def _backup_existing_file(self, target: Path, rel_posix: str) -> Optional[str]:
        if not target.is_file() or target.stat().st_size == 0:
            return None
        self.config.backups_dir.mkdir(parents=True, exist_ok=True)
        safe_name = rel_posix.replace("/", "__").replace("\\", "__")
        stamp = int(time.time() * 1000)
        backup_path = self.config.backups_dir / f"{stamp}_{safe_name}"
        shutil.copy2(target, backup_path)
        return backup_path.name

    # ------------------------------------------------------------------
    # Unified Safe Write (Used by both `write_file` and Inline `<file>`)
    # ------------------------------------------------------------------
    def _perform_safe_write(
        self,
        rel_path: str,
        content: str,
        source: str,
        allow_shrink: bool = False,
    ) -> Dict[str, Any]:
        target, rel_posix = self._resolve_workspace_path(rel_path)
        self._validate_content_safety(content)

        is_existing = target.is_file()
        is_placeholder = self._is_placeholder_file(target) if is_existing else False

        allowed, reason = self.lock_manager.check_write_permission(
            rel_posix,
            is_existing=is_existing,
            is_placeholder=is_placeholder,
        )
        if not allowed:
            raise PermissionError(reason)

        new_bytes = len(content.encode("utf-8"))
        if is_existing and not is_placeholder and not allow_shrink:
            old_bytes = target.stat().st_size
            min_allowed_bytes = int(old_bytes * (1.0 - SHRINK_GUARD_MAX_DROP_RATIO))
            if old_bytes >= SHRINK_GUARD_MIN_EXISTING_BYTES and new_bytes < min_allowed_bytes:
                old_lines = len(target.read_text(encoding="utf-8", errors="replace").splitlines())
                new_lines = len(content.splitlines())
                drop_pct = round((1.0 - (new_bytes / old_bytes)) * 100.0, 1)
                raise ValueError(
                    f"SHRINK_GUARD_BLOCKED: Refused to overwrite '{rel_posix}' because content shrank by "
                    f"{drop_pct}% ({old_bytes} bytes / {old_lines} lines -> {new_bytes} bytes / {new_lines} lines). "
                    "This usually indicates accidental output truncation. Use patch_file for targeted edits, "
                    'or pass allow_shrink=true (or <file path="..." allow_shrink="true">) if this deletion is intentional.'
                )

        backup_name = self._backup_existing_file(target, rel_posix) if (is_existing and not is_placeholder) else None
        atomic_write_text(target, content)

        self.lock_manager.mark_modified(rel_posix)
        self.lock_manager.record_read(rel_posix)
        if self._on_file_modified:
            self._on_file_modified(rel_posix)

        fp = self.verification_manager.compute_worktree_fingerprint()
        result: Dict[str, Any] = {
            "status": "ok",
            "source": source,
            "path": rel_posix,
            "bytes_written": new_bytes,
            "lines_written": len(content.splitlines()),
            "backup": backup_name,
            "worktree_fingerprint": fp,
        }
        if backup_name:
            result["restore_hint"] = f"Use restore_backup(path='{rel_posix}', backup_name='{backup_name}') to revert."
        return result

    def extract_and_write_inline_files(self, assistant_text: str) -> Tuple[List[str], List[Dict[str, str]]]:
        """
        Extract `<file path="...">...</file>` and fenced file blocks from assistant text
        and write them through the exact same security & lock pipeline.
        Returns (written_paths, errors).
        """
        if self.compaction_lock or not assistant_text:
            return [], []

        blocks = extract_inline_file_blocks(assistant_text)
        written: List[str] = []
        errors: List[Dict[str, str]] = []

        for block in blocks:
            try:
                res = self._perform_safe_write(
                    block.path,
                    block.content,
                    source=block.format_kind,
                    allow_shrink=block.allow_shrink,
                )
                written.append(res["path"])
                self.events.emit(
                    EventType.INLINE_FILE_WRITTEN,
                    f"[AUTO-WRITER] Wrote {res['path']} ({res['bytes_written']} bytes)",
                    data=res,
                    level="success",
                )
            except Exception as err:
                err_info = {"path": block.path, "error": str(err)}
                errors.append(err_info)
                self.events.emit(
                    EventType.LOG,
                    f"[AUTO-WRITER BLOCKED] {block.path}: {err}",
                    data=err_info,
                    level="warning",
                )

        return written, errors

    # ------------------------------------------------------------------
    # Tool Dispatcher
    # ------------------------------------------------------------------
    def execute(self, name: str, args: Dict[str, Any]) -> str:
        if self.compaction_lock:
            payload = json.dumps(
                {
                    "error": (
                        "COMPACTION_LOCK_ACTIVE: Context threshold reached. "
                        "Tools are locked until you emit the raw JSON continuation report."
                    )
                },
                ensure_ascii=False,
            )
            return payload + (f"\n{self.compaction_signal_text}" if self.compaction_signal_text else "")

        try:
            if name == "list_dir":
                target, rel_posix = self._resolve_workspace_path(args.get("path", "."), allow_root=True)
                if not target.exists():
                    return json.dumps({"error": f"Directory not found: {rel_posix}"})
                if not target.is_dir():
                    return json.dumps({"error": f"Not a directory: {rel_posix}"})
                entries = []
                for p in sorted(target.iterdir()):
                    if p.name in IGNORED_DIR_NAMES or p.name == "user_request.json" or p.name.startswith("readed_user_request_"):
                        continue
                    entries.append(f"{p.name}/" if p.is_dir() else p.name)
                return json.dumps({"path": rel_posix, "entries": entries}, ensure_ascii=False)

            if name == "read_file":
                log_target = self._resolve_readonly_terminal_log(args["path"])
                if log_target is not None:
                    target, rel_posix = log_target
                    is_terminal_log = True
                else:
                    target, rel_posix = self._resolve_workspace_path(args["path"])
                    is_terminal_log = False
                if not target.is_file():
                    return json.dumps({"error": f"File not found: {rel_posix}"})
                raw_text = target.read_text(encoding="utf-8", errors="replace")
                if not is_terminal_log:
                    self.lock_manager.record_read(rel_posix)

                lines = raw_text.splitlines(keepends=True)
                total_lines = len(lines)
                start_line = args.get("start_line")
                end_line = args.get("end_line")
                if start_line is not None or end_line is not None:
                    s_idx = max(1, int(start_line or 1)) - 1
                    e_idx = int(end_line) if end_line is not None else total_lines
                    out = "".join(lines[s_idx:e_idx])
                else:
                    out = raw_text

                if len(out) > self.config.max_tool_output_chars:
                    out = (
                        out[: self.config.max_tool_output_chars]
                        + f"\n...[TRUNCATED AT {self.config.max_tool_output_chars} CHARS | total_lines={total_lines} "
                        f"— use start_line/end_line]..."
                    )
                return out

            if name == "search_text":
                query = str(args.get("query", ""))
                if not query:
                    return json.dumps({"error": "Search query cannot be empty."})
                is_regex = bool(args.get("is_regex", False))
                search_root, _ = self._resolve_workspace_path(args.get("path", "."), allow_root=True)
                if not search_root.exists():
                    return json.dumps({"error": f"Search path not found: {args.get('path')}"})

                compiled = re.compile(query) if is_regex else None
                matches: List[str] = []

                def _scan_file(fpath: Path) -> bool:
                    try:
                        if fpath.stat().st_size > self.config.max_file_size_bytes:
                            return False
                        rel = fpath.resolve().relative_to(self.workspace_root).as_posix()
                        text = fpath.read_text(encoding="utf-8", errors="ignore")
                        for idx, line in enumerate(text.splitlines(), 1):
                            hit = bool(compiled.search(line)) if compiled else (query in line)
                            if hit:
                                matches.append(f"{rel}:{idx}: {line.strip()[:200]}")
                                if len(matches) >= 60:
                                    return True
                    except Exception:
                        return False
                    return False

                if search_root.is_file():
                    if _scan_file(search_root):
                        return json.dumps({"matches": matches, "truncated": True}, ensure_ascii=False)
                    return json.dumps({"matches": matches, "truncated": False}, ensure_ascii=False)

                for root_dir, dirnames, filenames in os.walk(search_root):
                    dirnames[:] = [d for d in sorted(dirnames) if d not in IGNORED_DIR_NAMES]
                    for fname in sorted(filenames):
                        if fname == "user_request.json" or fname.startswith("readed_user_request_"):
                            continue
                        if _scan_file(Path(root_dir) / fname):
                            return json.dumps({"matches": matches, "truncated": True}, ensure_ascii=False)

                return json.dumps({"matches": matches, "truncated": False}, ensure_ascii=False)

            if name == "write_file":
                res = self._perform_safe_write(
                    args["path"],
                    args["content"],
                    source="write_file",
                    allow_shrink=bool(args.get("allow_shrink", False)),
                )
                return json.dumps(res, ensure_ascii=False)

            if name == "patch_file":
                target, rel_posix = self._resolve_workspace_path(args["path"])
                old_str = str(args.get("target_snippet", ""))
                new_str = str(args.get("replacement_snippet", ""))

                is_existing = target.is_file()
                is_placeholder = self._is_placeholder_file(target) if is_existing else False

                allowed, reason = self.lock_manager.check_write_permission(
                    rel_posix,
                    is_existing=is_existing,
                    is_placeholder=is_placeholder,
                )
                if not allowed:
                    raise PermissionError(reason)

                self._validate_content_safety(new_str)

                # Pragmatic auto-heal: creating missing file or replacing empty placeholder
                if not is_existing or is_placeholder:
                    self._validate_content_safety(new_str)
                    atomic_write_text(target, new_str)
                    self.lock_manager.mark_modified(rel_posix)
                    self.lock_manager.record_read(rel_posix)
                    if self._on_file_modified:
                        self._on_file_modified(rel_posix)
                    return json.dumps(
                        {
                            "status": "created_from_patch" if not is_existing else "overwrote_placeholder",
                            "path": rel_posix,
                            "worktree_fingerprint": self.verification_manager.compute_worktree_fingerprint(),
                        },
                        ensure_ascii=False,
                    )

                content = target.read_text(encoding="utf-8", errors="replace")
                if not old_str or old_str not in content:
                    return json.dumps(
                        {
                            "error": (
                                f"target_snippet not found in {rel_posix} (length {len(content)} chars). "
                                f"Call read_file('{rel_posix}') first, or output the complete file using "
                                f'<file path="{rel_posix}">...code...</file>.'
                            )
                        },
                        ensure_ascii=False,
                    )

                updated = content.replace(old_str, new_str, 1)
                self._validate_content_safety(updated)
                backup_name = self._backup_existing_file(target, rel_posix)
                atomic_write_text(target, updated)
                self.lock_manager.mark_modified(rel_posix)
                if self._on_file_modified:
                    self._on_file_modified(rel_posix)

                return json.dumps(
                    {
                        "status": "patched",
                        "path": rel_posix,
                        "backup": backup_name,
                        "worktree_fingerprint": self.verification_manager.compute_worktree_fingerprint(),
                    },
                    ensure_ascii=False,
                )
            if name == "delete_file":
                target, rel_posix = self._resolve_workspace_path(args["path"], allow_root=False)
                if not target.exists():
                    return json.dumps({"error": f"File not found: {rel_posix}"}, ensure_ascii=False)
                if target.is_dir():
                    return json.dumps({"error": f"Cannot delete directory via delete_file: {rel_posix}"}, ensure_ascii=False)
                allowed, reason_msg = self.lock_manager.check_delete_permission(rel_posix)
                if not allowed:
                    raise PermissionError(reason_msg)
                backup_name = self._backup_existing_file(target, rel_posix)
                target.unlink()
                return json.dumps(
                    {
                        "status": "deleted",
                        "path": rel_posix,
                        "backup": backup_name,
                        "reason": str(args.get("reason", "")).strip()[:200],
                        "worktree_fingerprint": self.verification_manager.compute_worktree_fingerprint(),
                    },
                    ensure_ascii=False,
                )

            if name == "list_backups":
                backups_dir = self.config.backups_dir
                if not backups_dir.is_dir():
                    return json.dumps({"backups": []}, ensure_ascii=False)

                filter_suffix: Optional[str] = None
                filter_path = str(args.get("path", "") or "").strip()
                if filter_path:
                    _, rel_filter = self._resolve_workspace_path(filter_path, allow_root=False)
                    filter_suffix = "_" + rel_filter.replace("/", "__").replace("\\", "__")

                items: List[Dict[str, Any]] = []
                for p in sorted(backups_dir.iterdir(), key=lambda x: x.name, reverse=True):
                    if not p.is_file():
                        continue
                    if filter_suffix and not p.name.endswith(filter_suffix):
                        continue
                    parts = p.name.split("_", 1)
                    inferred = parts[1].replace("__", "/") if len(parts) == 2 else p.name
                    items.append(
                        {
                            "backup_name": p.name,
                            "inferred_path": inferred,
                            "size_bytes": p.stat().st_size,
                        }
                    )
                    if len(items) >= 30:
                        break
                return json.dumps({"backups": items}, ensure_ascii=False)

            if name == "restore_backup":
                target, rel_posix = self._resolve_workspace_path(args["path"], allow_root=False)
                raw_backup = str(args.get("backup_name", "") or "").strip()
                if not raw_backup or Path(raw_backup).name != raw_backup or "/" in raw_backup or "\\" in raw_backup:
                    raise PermissionError("Invalid backup_name.")

                backups_root = self.config.backups_dir.resolve()
                backup_candidate = backups_root / raw_backup
                backup_file = backup_candidate.resolve()
                try:
                    backup_file.relative_to(backups_root)
                except ValueError:
                    raise PermissionError("Backup path traversal blocked.")
                self._check_no_symlink_escape(backups_root, backup_candidate)
                if not backup_file.is_file():
                    return json.dumps({"error": f"Backup not found: {raw_backup}"}, ensure_ascii=False)

                safe_name = rel_posix.replace("/", "__").replace("\\", "__")
                if not re.fullmatch(r"\d+_" + re.escape(safe_name), raw_backup):
                    raise PermissionError(
                        f"Backup '{raw_backup}' does not match target path '{rel_posix}'."
                    )

                is_existing = target.is_file()
                is_placeholder = self._is_placeholder_file(target) if is_existing else False
                allowed, reason = self.lock_manager.check_write_permission(
                    rel_posix,
                    is_existing=is_existing,
                    is_placeholder=is_placeholder,
                )
                if not allowed:
                    raise PermissionError(reason)

                restored_content = backup_file.read_text(encoding="utf-8", errors="replace")
                self._validate_content_safety(restored_content)
                pre_restore_backup = (
                    self._backup_existing_file(target, rel_posix) if (is_existing and not is_placeholder) else None
                )
                atomic_write_text(target, restored_content)
                self.lock_manager.mark_modified(rel_posix)
                self.lock_manager.record_read(rel_posix)
                if self._on_file_modified:
                    self._on_file_modified(rel_posix)

                return json.dumps(
                    {
                        "status": "restored",
                        "path": rel_posix,
                        "restored_from": raw_backup,
                        "previous_state_backup": pre_restore_backup,
                        "bytes_restored": len(restored_content.encode("utf-8")),
                        "lines_restored": len(restored_content.splitlines()),
                        "worktree_fingerprint": self.verification_manager.compute_worktree_fingerprint(),
                    },
                    ensure_ascii=False,
                )

            if name == "list_skills":
                target, rel_posix = self._resolve_skills_path(args.get("path", "."), allow_root=True)
                if not target.is_dir():
                    return json.dumps({"error": f"Skills directory not found: {rel_posix}"})
                entries = [
                    f"{p.name}/" if p.is_dir() else p.name
                    for p in sorted(target.iterdir())
                    if not p.name.startswith(".")
                ]
                return json.dumps({"skills_path": rel_posix, "entries": entries}, ensure_ascii=False)

            if name == "read_skill":
                target, rel_posix = self._resolve_skills_path(args["path"], allow_root=False)
                if not target.is_file():
                    return json.dumps({"error": f"Skill file not found: {rel_posix}"})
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

            if name == "lock_file":
                target, rel_posix = self._resolve_workspace_path(args["path"])
                if not target.is_file():
                    return json.dumps({"error": f"Cannot register lock candidate; file does not exist: {rel_posix}"})
                phase_id = self._get_active_phase_id()
                self.lock_manager.register_lock_candidate(rel_posix, phase_id)
                return json.dumps(
                    {
                        "status": "lock_candidate_registered",
                        "path": rel_posix,
                        "owner_phase_id": phase_id,
                        "note": "File will be locked atomically once phase verification passes.",
                    },
                    ensure_ascii=False,
                )

            if name == "run_checks":
                phase_id = self._get_active_phase_id()
                commands = self._get_active_verification_commands()
                suite = self.verification_manager.run_phase_checks(phase_id, commands)
                return json.dumps(suite.to_dict(), indent=2, ensure_ascii=False)

            if name == "run_terminal":
                cmd_str = str(args.get("command", "")).strip()
                allowlist = list(self.config.allowed_commands) + list(self._get_active_verification_commands())
                pre_lock_snap = self._snapshot_locked_files()
                res = self.verification_manager.run_single_allowed_command(cmd_str, allowlist)
                lock_guard_report = self._verify_and_guard_locked_files(pre_lock_snap)
                payload = res.to_dict()
                full_log_path = getattr(res, "_full_output_path", None)
                if full_log_path:
                    payload["stdout_truncated"] = bool(getattr(res, "_stdout_truncated", False))
                    payload["stderr_truncated"] = bool(getattr(res, "_stderr_truncated", False))
                    payload["full_output_path"] = full_log_path
                    payload["read_hint"] = (
                        f"Output was truncated to the last 4000 chars. Use "
                        f"read_file(path='{full_log_path}', start_line=1, end_line=200) to inspect full output."
                    )
                if lock_guard_report is not None:
                    payload["locked_file_guard"] = lock_guard_report
                return json.dumps(payload, indent=2, ensure_ascii=False)

            if name == "complete_phase":
                if self._on_complete_phase is None:
                    return json.dumps({"error": "Phase completion handler is not attached."})
                outcome = self._on_complete_phase(args)
                return json.dumps(outcome, indent=2, ensure_ascii=False)

            return json.dumps({"error": f"Unknown tool: '{name}'"})

        except Exception as err:
            return json.dumps({"error": str(err)}, ensure_ascii=False)