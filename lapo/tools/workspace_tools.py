"""
Confined, lock-aware Workspace & read-only Skills tool executor.
Shared identically by GUI and CLI sessions.
Delegates JSON schemas to `tool_schemas.py` and confinement/lock guards to `workspace_security.py`.
"""

from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from lapo.config import RuntimeConfig
from lapo.core.multimodal import (
    VISION_UNAVAILABLE,
    VISION_UNKNOWN,
    ImageDecodeError,
    encode_image_for_vision,
)
from lapo.core.terminal_runner import TerminalApprovalCallback
from lapo.core.verification_cache import is_test_or_mock_path
from lapo.events import EventBus, EventType
from lapo.models import atomic_write_text
from lapo.tools.inline_file_writer import extract_inline_file_blocks
from lapo.tools.tool_schemas import (
    COMPACTION_STUB_PREFIX,
    COMPACTION_STUB_PREFIXES,
    IGNORED_DIR_NAMES,
    MUTATING_TOOLS,
    PLACEHOLDER_MARKERS,
    PLACEHOLDER_MAX_CHARS,
    PROTECTED_ROOT_NAMES,
    SHRINK_GUARD_MAX_DROP_RATIO,
    SHRINK_GUARD_MIN_EXISTING_BYTES,
    TOOLS_SCHEMA,
)
from lapo.tools.workspace_security import (
    backup_existing_file,
    check_no_symlink_escape,
    effective_locked_file_policy,
    is_inside_snapshot_backup_root,
    is_placeholder_file,
    quarantine_mutated_file,
    resolve_readonly_terminal_log,
    resolve_skills_path,
    resolve_workspace_path,
    snapshot_locked_files,
    validate_content_safety,
    verify_and_guard_locked_files,
)

__all__ = [
    "COMPACTION_STUB_PREFIX",
    "COMPACTION_STUB_PREFIXES",
    "IGNORED_DIR_NAMES",
    "MUTATING_TOOLS",
    "PLACEHOLDER_MARKERS",
    "PLACEHOLDER_MAX_CHARS",
    "PROTECTED_ROOT_NAMES",
    "SHRINK_GUARD_MAX_DROP_RATIO",
    "SHRINK_GUARD_MIN_EXISTING_BYTES",
    "TOOLS_SCHEMA",
    "WorkspaceTools",
]


class WorkspaceTools:
    """
    Executes model tool calls and inline `<file>` writes with strict security,
    backup creation, file-lock enforcement, terminal profile routing, and dependency read tracking.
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
        on_busy_start: Optional[Callable[[], None]] = None,
        on_busy_end: Optional[Callable[[], None]] = None,
        stop_event: Optional[threading.Event] = None,
        terminal_approval_callback: Optional[TerminalApprovalCallback] = None,
        get_vision_capability: Optional[Callable[[], str]] = None,
        on_visual_check_skipped: Optional[Callable[[Dict[str, Any]], None]] = None,
        get_active_modified_files: Optional[Callable[[], List[str]]] = None,
        get_is_final_phase: Optional[Callable[[], Optional[bool]]] = None,
        get_model_name: Optional[Callable[[], str]] = None,
        lookup_visual_evidence: Optional[Callable[[str, str, str], Optional[Dict[str, Any]]]] = None,
        on_image_attached: Optional[Callable[[Dict[str, Any]], None]] = None,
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
        self._on_busy_start = on_busy_start
        self._on_busy_end = on_busy_end
        self._stop_event = stop_event
        self._terminal_approval_callback = terminal_approval_callback
        self._get_vision_capability = get_vision_capability or (lambda: VISION_UNKNOWN)
        self._on_visual_check_skipped = on_visual_check_skipped
        self._get_active_modified_files = get_active_modified_files or (lambda: [])
        self._get_is_final_phase = get_is_final_phase or (lambda: None)
        self._get_model_name = get_model_name or (lambda: self.config.model_name)
        self._lookup_visual_evidence = lookup_visual_evidence
        self._on_image_attached = on_image_attached

        self.compaction_lock: bool = False
        self.compaction_signal_text: str = ""
        self._pending_image_attachments: List[Dict[str, Any]] = []

    # ------------------------------------------------------------------
    # Delegated Security & Guard Wrappers (100% backward-compatible)
    # ------------------------------------------------------------------
    def _is_inside_snapshot_backup_root(self, resolved: Path) -> bool:
        return is_inside_snapshot_backup_root(self.config, resolved)

    def _check_no_symlink_escape(self, base: Path, candidate: Path) -> None:
        check_no_symlink_escape(base, candidate)

    def _resolve_workspace_path(self, rel_path: str, allow_root: bool = False) -> Tuple[Path, str]:
        return resolve_workspace_path(self.config, self.workspace_root, rel_path, allow_root=allow_root)

    def _resolve_skills_path(self, rel_path: str, allow_root: bool = False) -> Tuple[Path, str]:
        return resolve_skills_path(self.skills_root, rel_path, allow_root=allow_root)

    def _resolve_readonly_terminal_log(self, rel_path: str) -> Optional[Tuple[Path, str]]:
        return resolve_readonly_terminal_log(self.config, self.workspace_root, rel_path)

    def _snapshot_locked_files(self) -> Dict[str, Tuple[Path, str, bytes]]:
        return snapshot_locked_files(self.config, self.workspace_root, self.lock_manager)

    def _quarantine_mutated_file(self, target: Path, rel_posix: str) -> Optional[str]:
        return quarantine_mutated_file(self.config, target, rel_posix)

    def _effective_locked_file_policy(self) -> str:
        return effective_locked_file_policy(self.config)

    def _verify_and_guard_locked_files(
        self,
        pre_snap: Dict[str, Tuple[Path, str, bytes]],
    ) -> Optional[Dict[str, Any]]:
        return verify_and_guard_locked_files(
            self.config,
            self.events,
            pre_snap,
            backup_fn=self._backup_existing_file,
        )

    def _validate_content_safety(self, content: str) -> None:
        validate_content_safety(self.config, content)

    def _is_placeholder_file(self, path: Path) -> bool:
        return is_placeholder_file(path)

    def _backup_existing_file(self, target: Path, rel_posix: str) -> Optional[str]:
        return backup_existing_file(self.config, target, rel_posix)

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
        """Extract `<file path="...">...</file>` blocks and write them through the safe pipeline."""
        if self.compaction_lock or not assistant_text:
            return [], []

        blocks = extract_inline_file_blocks(assistant_text)
        if not blocks:
            return [], []

        written: List[str] = []
        errors: List[Dict[str, str]] = []

        if self._on_busy_start:
            self._on_busy_start()
        try:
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
        finally:
            if self._on_busy_end:
                self._on_busy_end()

        return written, errors

    # ------------------------------------------------------------------
    # Tool Handlers & Dispatcher
    # ------------------------------------------------------------------
    def _handle_list_dir(self, args: Dict[str, Any]) -> str:
        target, rel_posix = self._resolve_workspace_path(args.get("path", "."), allow_root=True)
        if not target.exists():
            return json.dumps({"error": f"Directory not found: {rel_posix}"})
        if not target.is_dir():
            return json.dumps({"error": f"Not a directory: {rel_posix}"})
        entries = []
        for p in sorted(target.iterdir()):
            if (
                p.name in IGNORED_DIR_NAMES
                or p.name == "user_request.json"
                or p.name.startswith("readed_user_request_")
                or self._is_inside_snapshot_backup_root(p.resolve())
            ):
                continue
            entries.append(f"{p.name}/" if p.is_dir() else p.name)
        return json.dumps({"path": rel_posix, "entries": entries}, ensure_ascii=False)

    def _handle_read_file(self, args: Dict[str, Any]) -> str:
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

    def _handle_search_text(self, args: Dict[str, Any]) -> str:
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
                if self._is_inside_snapshot_backup_root(fpath.resolve()):
                    return False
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
            return json.dumps({"matches": matches, "truncated": _scan_file(search_root)}, ensure_ascii=False)

        for root_dir, dirnames, filenames in os.walk(search_root):
            root_path = Path(root_dir)
            dirnames[:] = [
                d
                for d in sorted(dirnames)
                if d not in IGNORED_DIR_NAMES
                and not self._is_inside_snapshot_backup_root((root_path / d).resolve())
            ]
            for fname in sorted(filenames):
                if fname == "user_request.json" or fname.startswith("readed_user_request_"):
                    continue
                if _scan_file(root_path / fname):
                    return json.dumps({"matches": matches, "truncated": True}, ensure_ascii=False)

        return json.dumps({"matches": matches, "truncated": False}, ensure_ascii=False)

    def _handle_patch_file(self, args: Dict[str, Any]) -> str:
        target, rel_posix = self._resolve_workspace_path(args["path"])
        if "replacement_snippet" not in args or args.get("replacement_snippet") is None:
            unexpected = [
                k for k in args.keys() if k not in ("path", "target_snippet", "replacement_snippet")
            ]
            hint = f" Unexpected key(s) received: {unexpected}." if unexpected else ""
            return json.dumps(
                {
                    "error": (
                        "PATCH_MISSING_REPLACEMENT: Required parameter 'replacement_snippet' is missing or null."
                        f"{hint} Refusing to patch so 'target_snippet' is not silently deleted. "
                        'Pass "replacement_snippet" explicitly (use "" only when deletion is intentional).'
                    )
                },
                ensure_ascii=False,
            )
        old_str = str(args.get("target_snippet", ""))
        new_str = str(args["replacement_snippet"])

        is_existing = target.is_file()
        is_placeholder = self._is_placeholder_file(target) if is_existing else False
        allowed, reason = self.lock_manager.check_write_permission(
            rel_posix, is_existing=is_existing, is_placeholder=is_placeholder
        )
        if not allowed:
            raise PermissionError(reason)

        if new_str:
            self._validate_content_safety(new_str)

        if not is_existing or is_placeholder:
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

    def _handle_restore_backup(self, args: Dict[str, Any]) -> str:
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
            raise PermissionError(f"Backup '{raw_backup}' does not match target path '{rel_posix}'.")

        is_existing = target.is_file()
        is_placeholder = self._is_placeholder_file(target) if is_existing else False
        allowed, reason = self.lock_manager.check_write_permission(
            rel_posix, is_existing=is_existing, is_placeholder=is_placeholder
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

    def consume_pending_image_attachments(self) -> List[Dict[str, Any]]:
        """Drain and return queued vision image attachments for the active turn."""
        items = list(self._pending_image_attachments)
        self._pending_image_attachments.clear()
        return items
    def _handle_inspect_image(self, args: Dict[str, Any]) -> str:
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
            target, rel_posix = self._resolve_skills_path(rel_raw, allow_root=False)
        else:
            target, rel_posix = self._resolve_workspace_path(rel_raw, allow_root=False)
        if not target.is_file():
            hint = ""
            if source == "workspace" and self.skills_root is not None:
                try:
                    s_target, _ = self._resolve_skills_path(rel_raw, allow_root=False)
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
            if self._on_visual_check_skipped is not None:
                try:
                    self._on_visual_check_skipped(decode_entry)
                except Exception:
                    pass
            self.events.emit(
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
        vis_cap = str(self._get_vision_capability() or VISION_UNKNOWN)
        if vis_cap == VISION_UNAVAILABLE:
            entry = {
                "source": source,
                "path": rel_posix,
                "question": question,
                "sha256": encoded.get("sha256", ""),
                "reason": "vision_unavailable",
                "status": "unverified_vision_unavailable",
            }
            if self._on_visual_check_skipped is not None:
                try:
                    self._on_visual_check_skipped(entry)
                except Exception:
                    pass
            self.events.emit(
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
        model_id = str(self._get_model_name() or self.config.model_name or "")
        if not force_recheck and self._lookup_visual_evidence is not None and encoded.get("sha256"):
            prev_ev = self._lookup_visual_evidence(encoded["sha256"], question, model_id)
            if prev_ev is not None:
                self.events.emit(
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
        self._pending_image_attachments.append(attachment)
        if self._on_image_attached is not None:
            try:
                self._on_image_attached(attachment)
            except Exception:
                pass
        dim_lbl = f"{encoded['width']}x{encoded['height']}" if encoded["width"] and encoded["height"] else "raw"
        self.events.emit(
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
    def _handle_read_skill(self, args: Dict[str, Any]) -> str:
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

    def _handle_run_terminal(self, args: Dict[str, Any]) -> str:
        cmd_str = str(args.get("command", "")).strip()
        allowlist = list(self.config.allowed_commands) + list(self._get_active_verification_commands())
        pre_lock_snap = self._snapshot_locked_files()
        if hasattr(self.verification_manager, "run_terminal_command"):
            res = self.verification_manager.run_terminal_command(
                cmd_str,
                allowlist,
                phase_id=self._get_active_phase_id(),
                stop_event=self._stop_event,
                approval_callback=self._terminal_approval_callback,
            )
        else:
            res = self.verification_manager.run_single_allowed_command(cmd_str, allowlist)
        lock_guard_report = self._verify_and_guard_locked_files(pre_lock_snap)
        payload = res.to_dict()
        term_meta = getattr(res, "_terminal_meta", None)
        if isinstance(term_meta, dict):
            payload["terminal_meta"] = term_meta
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

        track_busy = name in MUTATING_TOOLS
        if track_busy and self._on_busy_start:
            self._on_busy_start()

        try:
            if name == "list_dir":
                return self._handle_list_dir(args)
            if name == "read_file":
                return self._handle_read_file(args)
            if name == "search_text":
                return self._handle_search_text(args)
            if name == "write_file":
                pre_exists = False
                rel_check = ""
                try:
                    t_pre, rel_check = self._resolve_workspace_path(args["path"], allow_root=False)
                    pre_exists = t_pre.exists()
                except Exception:
                    pass
                res = self._perform_safe_write(
                    args["path"],
                    args["content"],
                    source="write_file",
                    allow_shrink=bool(args.get("allow_shrink", False)),
                )
                if not pre_exists and rel_check and is_test_or_mock_path(rel_check):
                    locked_tests = [
                        d.get("path")
                        for d in self.lock_manager.list_locks_dicts()
                        if d.get("path") and is_test_or_mock_path(str(d.get("path")))
                    ]
                    if locked_tests and isinstance(res, dict):
                        res["test_reuse_advisory"] = (
                            f"New test/mock file '{rel_check}' created while {len(locked_tests)} locked test file(s) "
                            f"already exist (e.g. {', '.join(str(x) for x in locked_tests[:4])}). "
                            "Ensure this covers genuinely new behavior and does not duplicate existing suites."
                        )
                        self.events.emit(
                            EventType.LOG,
                            f"[TEST GUARD ADVISORY] {res['test_reuse_advisory']}",
                            level="warning",
                        )
                return json.dumps(res, ensure_ascii=False)
            if name == "patch_file":
                return self._handle_patch_file(args)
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
                    if not p.is_file() or (filter_suffix and not p.name.endswith(filter_suffix)):
                        continue
                    parts = p.name.split("_", 1)
                    inferred = parts[1].replace("__", "/") if len(parts) == 2 else p.name
                    items.append({"backup_name": p.name, "inferred_path": inferred, "size_bytes": p.stat().st_size})
                    if len(items) >= 30:
                        break
                return json.dumps({"backups": items}, ensure_ascii=False)
            if name == "restore_backup":
                return self._handle_restore_backup(args)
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
                return self._handle_read_skill(args)
            if name == "inspect_image":
                return self._handle_inspect_image(args)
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
                suite = self.verification_manager.run_phase_checks(
                    self._get_active_phase_id(),
                    self._get_active_verification_commands(),
                    modified_files=self._get_active_modified_files(),
                    is_final_phase=self._get_is_final_phase(),
                    use_cache=not bool(args.get("force_rerun", False)),
                )
                return json.dumps(suite.to_dict(), indent=2, ensure_ascii=False)
            if name == "run_terminal":
                return self._handle_run_terminal(args)
            if name == "complete_phase":
                if self._on_complete_phase is None:
                    return json.dumps({"error": "Phase completion handler is not attached."})
                return json.dumps(self._on_complete_phase(args), indent=2, ensure_ascii=False)
            return json.dumps({"error": f"Unknown tool: '{name}'"})
        except Exception as err:
            return json.dumps({"error": str(err)}, ensure_ascii=False)
        finally:
            if track_busy and self._on_busy_end:
                self._on_busy_end()