"""
Atomic Phase Milestone & Periodic Snapshot manager with crash-recoverable,
journaled Phase Rollback / Roll-Forward (`restore_journal.json`) and safe
trace-free snapshot deletion for LAPO.

Delegates models/identity parsing to `backup_models.py` and journaled restore
logic to `backup_restore.py`.
"""

from __future__ import annotations

import fnmatch
import hashlib
import os
import shutil
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from lapo import __version__
from lapo.config import RuntimeConfig
from lapo.core.backup_models import (
    ORCHESTRATOR_STATE_FILES,
    RESTORE_JOURNAL_FILENAME,
    SNAPSHOT_META_DIRNAME,
    SNAPSHOT_META_FILENAME,
    SNAPSHOT_SCHEMA_VERSION,
    SNAPSHOT_WORKSPACE_DIRNAME,
    RestoreOutcome,
    RestorePreview,
    SnapshotRecord,
    parse_snapshot_identity,
)
from lapo.core.backup_restore import (
    build_restore_preview,
    execute_journaled_restore,
)
from lapo.events import EventBus, EventType
from lapo.models import atomic_write_json, read_json_safe, sha256_file, utc_now_iso

__all__ = [
    "BackupManager",
    "ORCHESTRATOR_STATE_FILES",
    "RESTORE_JOURNAL_FILENAME",
    "RestoreOutcome",
    "RestorePreview",
    "SNAPSHOT_META_DIRNAME",
    "SNAPSHOT_META_FILENAME",
    "SNAPSHOT_SCHEMA_VERSION",
    "SNAPSHOT_WORKSPACE_DIRNAME",
    "SnapshotRecord",
    "parse_snapshot_identity",
]


class BackupManager:
    """
    Manages atomic Phase Milestone & Periodic Snapshots, crash-recoverable Rollback /
    Roll-Forward, and clean trace-free deletion of obsolete snapshots.
    """

    def __init__(self, config: RuntimeConfig, event_bus: Optional[EventBus] = None) -> None:
        self.config = config
        self.events = event_bus or EventBus()
        self._lock = threading.RLock()

        # Safe Boundary tracking (prevents snapshots mid-file-write or mid-terminal-command)
        self._busy_depth = 0
        self._pending_periodic_phase_id: Optional[int] = None
        self._last_periodic_monotonic: float = time.monotonic()
        self._last_workspace_fingerprint: Optional[str] = None

    # ------------------------------------------------------------------
    # Paths & Journal Helpers
    # ------------------------------------------------------------------
    @property
    def backup_root(self) -> Path:
        return self.config.snapshot_backups_root

    @property
    def restore_journal_path(self) -> Path:
        return self.config.orchestrator_dir / RESTORE_JOURNAL_FILENAME

    def inspect_incomplete_restore(self) -> Optional[Dict[str, Any]]:
        """Returns the journal dict if a previous restore crashed before completion."""
        data = read_json_safe(self.restore_journal_path)
        if isinstance(data, dict) and data.get("status") != "completed":
            return data
        return None

    def has_incomplete_restore(self) -> bool:
        return self.inspect_incomplete_restore() is not None

    def clear_incomplete_restore_journal(self) -> None:
        if self.restore_journal_path.is_file():
            self.restore_journal_path.unlink()

    # ------------------------------------------------------------------
    # Safe Boundary & Periodic Scheduling
    # ------------------------------------------------------------------
    def begin_busy(self) -> None:
        with self._lock:
            self._busy_depth += 1

    def end_busy(self) -> None:
        with self._lock:
            self._busy_depth = max(0, self._busy_depth - 1)

    @property
    def is_busy(self) -> bool:
        with self._lock:
            return self._busy_depth > 0

    def check_and_run_periodic_if_due(
        self,
        phase_id: int,
        *,
        force_now: bool = False,
    ) -> Optional[SnapshotRecord]:
        bkp = self.config.backup
        if not bkp.enabled or not bkp.periodic_enabled:
            return None
        interval_s = bkp.periodic_interval_seconds()
        if interval_s <= 0:
            return None

        now = time.monotonic()
        with self._lock:
            due = force_now or (now - self._last_periodic_monotonic) >= interval_s
            if not due:
                return None
            if self._busy_depth > 0:
                self._pending_periodic_phase_id = phase_id
                return None

        return self.create_snapshot(phase_id=phase_id, kind="periodic", skip_if_unchanged=True)

    def flush_pending_periodic(self) -> Optional[SnapshotRecord]:
        with self._lock:
            if self._busy_depth > 0 or self._pending_periodic_phase_id is None:
                return None
            phase_id = self._pending_periodic_phase_id
            self._pending_periodic_phase_id = None
        return self.create_snapshot(phase_id=phase_id, kind="periodic", skip_if_unchanged=True)

    # ------------------------------------------------------------------
    # Workspace Scanning & Exclusions
    # ------------------------------------------------------------------
    def _is_excluded(self, rel_posix: str, name: str) -> bool:
        if name in {".orchestrator", "backup"} or name.startswith("_tmp_backup_"):
            return True
        if name == "user_request.json" or name.startswith("readed_user_request_"):
            return True
        for pat in self.config.backup.exclude_patterns:
            if name == pat or fnmatch.fnmatch(name, pat) or fnmatch.fnmatch(rel_posix, pat):
                return True
        return False

    def _is_inside_backup_root(self, candidate: Path) -> bool:
        try:
            candidate.resolve().relative_to(self.backup_root.resolve())
            return True
        except ValueError:
            return False

    def _scan_workspace(self) -> Tuple[Dict[str, Dict[str, Any]], List[str], str]:
        ws = self.config.workspace_dir.resolve()
        manifest: Dict[str, Dict[str, Any]] = {}
        dirs: List[str] = []

        if ws.is_dir():
            for root_str, dirnames, filenames in os.walk(ws):
                root_path = Path(root_str)
                kept_dirs: List[str] = []
                for d in sorted(dirnames):
                    full_d = root_path / d
                    if full_d.is_symlink() or self._is_inside_backup_root(full_d):
                        continue
                    rel_d = full_d.relative_to(ws).as_posix()
                    if self._is_excluded(rel_d, d):
                        continue
                    kept_dirs.append(d)
                    dirs.append(rel_d)
                dirnames[:] = kept_dirs

                for fname in sorted(filenames):
                    full_f = root_path / fname
                    if full_f.is_symlink() or self._is_inside_backup_root(full_f):
                        continue
                    rel_f = full_f.relative_to(ws).as_posix()
                    if self._is_excluded(rel_f, fname):
                        continue
                    try:
                        st = full_f.stat()
                        digest = sha256_file(full_f)
                        manifest[rel_f] = {"sha256": digest, "size": int(st.st_size)}
                    except OSError:
                        continue

        hasher = hashlib.sha256()
        for rel_f in sorted(manifest.keys()):
            entry = manifest[rel_f]
            hasher.update(f"{rel_f}:{entry['size']}:{entry['sha256']}\n".encode("utf-8"))
        return manifest, sorted(dirs), hasher.hexdigest()

    # ------------------------------------------------------------------
    # Atomic Snapshot Creation
    # ------------------------------------------------------------------
    def _allocate_snapshot_dir(self, parent_dir: Path, prefix: str) -> Tuple[Path, str]:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        base_name = f"{prefix}_{stamp}"
        final_dir = parent_dir / base_name
        counter = 2
        while final_dir.exists():
            final_dir = parent_dir / f"{base_name}_{counter}"
            counter += 1
        return final_dir, final_dir.name

    def create_snapshot(
        self,
        phase_id: int,
        kind: str = "milestone",
        *,
        skip_if_unchanged: bool = False,
        note: str = "",
    ) -> Optional[SnapshotRecord]:
        if kind != "pre_rollback" and not self.config.backup.enabled:
            return None

        with self._lock:
            manifest, dirs, fingerprint = self._scan_workspace()
            if skip_if_unchanged and self._last_workspace_fingerprint == fingerprint:
                self._last_periodic_monotonic = time.monotonic()
                return None

            bucket = "pre_rollback" if kind == "pre_rollback" else f"phase{int(phase_id)}"
            if kind == "pre_rollback":
                prefix = "pre_rollback"
            elif kind == "stop_save":
                prefix = "stop_save"
            else:
                prefix = "backup"
            parent_dir = self.backup_root / bucket
            parent_dir.mkdir(parents=True, exist_ok=True)

            final_dir, folder_name = self._allocate_snapshot_dir(parent_dir, prefix)
            tmp_dir = parent_dir / f"_tmp_{folder_name}_{uuid.uuid4().hex[:8]}"

            ws_root = self.config.workspace_dir.resolve()
            ws_copy_dir = tmp_dir / SNAPSHOT_WORKSPACE_DIRNAME
            meta_dir = tmp_dir / SNAPSHOT_META_DIRNAME

            try:
                ws_copy_dir.mkdir(parents=True, exist_ok=True)
                meta_dir.mkdir(parents=True, exist_ok=True)

                for rel_d in dirs:
                    (ws_copy_dir / rel_d).mkdir(parents=True, exist_ok=True)

                verified_manifest: Dict[str, Dict[str, Any]] = {}
                total_bytes = 0
                for rel_f in manifest.keys():
                    src = ws_root / rel_f
                    dst = ws_copy_dir / rel_f
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, dst)
                    copied_sha = sha256_file(dst)
                    if src.is_file() and sha256_file(src) != copied_sha:
                        shutil.copy2(src, dst)
                        copied_sha = sha256_file(dst)
                    copied_size = int(dst.stat().st_size)
                    verified_manifest[rel_f] = {"sha256": copied_sha, "size": copied_size}
                    total_bytes += copied_size

                plan_id = ""
                session_finished = False
                resumable = False
                active_plan_phase_id = int(phase_id)
                copied_state_files: List[str] = []
                for fname in ORCHESTRATOR_STATE_FILES:
                    src_state = self.config.orchestrator_dir / fname
                    if src_state.is_file():
                        shutil.copy2(src_state, meta_dir / fname)
                        copied_state_files.append(fname)
                        if fname == "phase_execution_plan.json":
                            plan_obj = read_json_safe(src_state)
                            if isinstance(plan_obj, dict):
                                plan_id = str(plan_obj.get("plan_id") or "")
                                phases_list = plan_obj.get("phases") or []
                                completed_ids = plan_obj.get("completed_phase_ids") or []
                                session_finished = bool(plan_obj.get("is_finished", False)) or (
                                    len(phases_list) > 0 and len(completed_ids) >= len(phases_list)
                                )
                                resumable = not session_finished
                                try:
                                    active_plan_phase_id = int(plan_obj.get("active_phase_id") or phase_id)
                                except Exception:
                                    active_plan_phase_id = int(phase_id)

                snapshot_id = f"{bucket}/{folder_name}"
                created_at = utc_now_iso()
                parsed_phase, date_str, time_str, _ = parse_snapshot_identity(
                    bucket,
                    folder_name,
                    fallback_phase_id=int(phase_id),
                    fallback_created_at=created_at,
                )
                meta_payload = {
                    "schema_version": SNAPSHOT_SCHEMA_VERSION,
                    "snapshot_id": snapshot_id,
                    "phase_id": parsed_phase,
                    "kind": kind,
                    "created_at": created_at,
                    "date_str": date_str,
                    "time_str": time_str,
                    "plan_id": plan_id,
                    "lapo_version": __version__,
                    "workspace_dir": str(ws_root),
                    "workspace_fingerprint": fingerprint,
                    "file_count": len(verified_manifest),
                    "total_bytes": total_bytes,
                    "note": note,
                    "session_finished": session_finished,
                    "resumable": resumable,
                    "active_phase_id": active_plan_phase_id,
                    "state_files": copied_state_files,
                    "dirs": dirs,
                    "file_manifest": verified_manifest,
                }
                atomic_write_json(meta_dir / SNAPSHOT_META_FILENAME, meta_payload)
                os.replace(tmp_dir, final_dir)
            except Exception:
                shutil.rmtree(tmp_dir, ignore_errors=True)
                raise

            self._last_workspace_fingerprint = fingerprint
            if kind == "periodic":
                self._last_periodic_monotonic = time.monotonic()
                self._enforce_periodic_retention(phase_id)

            self._check_disk_usage_budget()

            record = SnapshotRecord(
                snapshot_id=snapshot_id,
                phase_id=parsed_phase,
                kind=kind,
                created_at=created_at,
                plan_id=plan_id,
                lapo_version=__version__,
                workspace_fingerprint=fingerprint,
                file_count=len(verified_manifest),
                total_bytes=total_bytes,
                path=str(final_dir),
                note=note,
                date_str=date_str,
                time_str=time_str,
                session_finished=session_finished,
                resumable=resumable,
                active_phase_id=active_plan_phase_id,
            )
            self.events.emit(
                EventType.BACKUP_CREATED,
                f"[BACKUP/{kind.upper()}] Saved {snapshot_id} (Phase {record.phase_id}, "
                f"{record.date_str} {record.time_str} | {record.file_count} files, "
                f"{record.total_bytes / 1024:.1f} KB)",
                data=record.to_dict(),
                level="success" if kind in ("milestone", "stop_save") else "info",
            )
            return record

    # ------------------------------------------------------------------
    # Retention, Disk Usage Guard & Explicit Deletion
    # ------------------------------------------------------------------
    def _enforce_periodic_retention(self, phase_id: int) -> None:
        limit = int(self.config.backup.max_periodic_per_phase)
        if limit <= 0:
            return
        periodic_snaps = [s for s in self.list_snapshots(phase_id=phase_id) if s.kind == "periodic"]
        for stale in periodic_snaps[limit:]:
            shutil.rmtree(Path(stale.path), ignore_errors=True)

    @staticmethod
    def _compute_dir_bytes(directory: Path) -> int:
        if not directory.is_dir():
            return 0
        total = 0
        for root_str, _dirs, files in os.walk(directory):
            for f in files:
                try:
                    total += (Path(root_str) / f).stat().st_size
                except OSError:
                    pass
        return total

    def compute_total_backup_bytes(self) -> int:
        return self._compute_dir_bytes(self.backup_root)

    def _check_disk_usage_budget(self) -> None:
        total_mb = self.compute_total_backup_bytes() / (1024 * 1024)
        warn_mb = int(self.config.backup.disk_warning_mb)
        max_mb = self.config.backup.max_total_mb

        if max_mb is not None and total_mb > max_mb:
            all_periodic = [s for s in self.list_snapshots() if s.kind == "periodic"]
            all_periodic.reverse()
            for old in all_periodic:
                if total_mb <= max_mb:
                    break
                shutil.rmtree(Path(old.path), ignore_errors=True)
                total_mb = self.compute_total_backup_bytes() / (1024 * 1024)
            if total_mb > max_mb:
                self.events.emit(
                    EventType.BACKUP_WARNING,
                    f"[BACKUP WARNING] Total backup size ({total_mb:.1f} MB) exceeds cap ({max_mb} MB); "
                    "milestones are preserved automatically.",
                    level="warning",
                )
        elif warn_mb > 0 and total_mb >= warn_mb:
            self.events.emit(
                EventType.BACKUP_WARNING,
                f"[BACKUP WARNING] Backup folder reached {total_mb:.1f} MB (warning threshold: {warn_mb} MB).",
                level="warning",
            )

    def delete_snapshot(self, snapshot_id: str) -> Dict[str, Any]:
        with self._lock:
            if self._busy_depth > 0:
                raise RuntimeError("Cannot delete snapshots while workspace tools or terminal commands are active.")

            snap_dir, meta = self._resolve_snapshot_dir(snapshot_id)
            canonical_id = str(meta.get("snapshot_id") or snapshot_id).strip().replace("\\", "/")

            incomplete = self.inspect_incomplete_restore()
            if incomplete is not None:
                protected_ids = {
                    str(incomplete.get("snapshot_id") or "").strip(),
                    str(incomplete.get("pre_rollback_id") or "").strip(),
                }
                if canonical_id in protected_ids:
                    raise RuntimeError(
                        f"Cannot delete '{canonical_id}' because it is referenced by an incomplete "
                        "restore journal. Complete or recover the rollback first."
                    )

            freed_bytes = self._compute_dir_bytes(snap_dir)
            parent_bucket = snap_dir.parent
            shutil.rmtree(snap_dir)

            try:
                if (
                    parent_bucket.is_dir()
                    and parent_bucket.resolve() != self.backup_root.resolve()
                    and not any(parent_bucket.iterdir())
                ):
                    parent_bucket.rmdir()
            except OSError:
                pass

            if self._last_workspace_fingerprint == meta.get("workspace_fingerprint"):
                self._last_workspace_fingerprint = None

            phase_id, date_str, time_str, _ = parse_snapshot_identity(
                parent_bucket.name,
                snap_dir.name,
                fallback_phase_id=int(meta.get("phase_id", 0)),
                fallback_created_at=str(meta.get("created_at") or ""),
            )
            result = {
                "deleted": True,
                "snapshot_id": canonical_id,
                "phase_id": phase_id,
                "date_str": date_str,
                "time_str": time_str,
                "kind": str(meta.get("kind") or ""),
                "freed_bytes": freed_bytes,
            }
            self.events.emit(
                EventType.LOG,
                f"[BACKUP DELETED] Permanently removed {canonical_id} "
                f"(Phase {phase_id}, {date_str} {time_str} | freed {freed_bytes / 1024:.1f} KB).",
                data=result,
                level="warning",
            )
            return result

    def delete_snapshots(self, snapshot_ids: List[str]) -> List[Dict[str, Any]]:
        return [self.delete_snapshot(sid) for sid in snapshot_ids]

    # ------------------------------------------------------------------
    # Listing, Lookup & Delegated Rollback / Roll-Forward
    # ------------------------------------------------------------------
    def _resolve_snapshot_dir(self, snapshot_id: str) -> Tuple[Path, Dict[str, Any]]:
        norm = str(snapshot_id or "").strip().replace("\\", "/").strip("/")
        if not norm or ".." in norm.split("/"):
            raise ValueError(f"Invalid snapshot_id: '{snapshot_id}'.")
        snap_dir = (self.backup_root / norm).resolve()
        try:
            snap_dir.relative_to(self.backup_root.resolve())
        except ValueError:
            raise ValueError(f"Snapshot path escapes backup root: '{snapshot_id}'.")
        meta_path = snap_dir / SNAPSHOT_META_DIRNAME / SNAPSHOT_META_FILENAME
        meta = read_json_safe(meta_path)
        if not isinstance(meta, dict):
            raise FileNotFoundError(f"Snapshot metadata not found or corrupted for '{snapshot_id}'.")
        return snap_dir, meta

    def list_snapshots(self, phase_id: Optional[int] = None) -> List[SnapshotRecord]:
        if not self.backup_root.is_dir():
            return []
        records: List[SnapshotRecord] = []
        for bucket_dir in sorted(self.backup_root.iterdir()):
            if not bucket_dir.is_dir() or bucket_dir.name.startswith("_tmp_"):
                continue
            for snap_dir in sorted(bucket_dir.iterdir()):
                if not snap_dir.is_dir() or snap_dir.name.startswith("_tmp_"):
                    continue
                meta = read_json_safe(snap_dir / SNAPSHOT_META_DIRNAME / SNAPSHOT_META_FILENAME)
                if not isinstance(meta, dict):
                    continue
                created_at = str(meta.get("created_at") or "")
                parsed_phase, date_str, time_str, inferred_kind = parse_snapshot_identity(
                    bucket_dir.name,
                    snap_dir.name,
                    fallback_phase_id=int(meta.get("phase_id", 0)),
                    fallback_created_at=created_at,
                )
                if phase_id is not None and parsed_phase != int(phase_id):
                    continue
                kind = str(meta.get("kind") or inferred_kind or "periodic")
                snap_plan = read_json_safe(snap_dir / SNAPSHOT_META_DIRNAME / "phase_execution_plan.json")
                if isinstance(snap_plan, dict):
                    phases_list = snap_plan.get("phases") or []
                    completed_ids = snap_plan.get("completed_phase_ids") or []
                    snap_finished = bool(snap_plan.get("is_finished", False)) or (
                        len(phases_list) > 0 and len(completed_ids) >= len(phases_list)
                    )
                    snap_resumable = not snap_finished
                    try:
                        snap_active_phase = int(snap_plan.get("active_phase_id") or parsed_phase)
                    except Exception:
                        snap_active_phase = parsed_phase
                elif "session_finished" in meta and "resumable" in meta:
                    snap_finished = bool(meta.get("session_finished", False))
                    snap_resumable = bool(meta.get("resumable", False))
                    snap_active_phase = int(meta.get("active_phase_id") or parsed_phase)
                else:
                    snap_finished = False
                    snap_resumable = False
                    snap_active_phase = parsed_phase
                records.append(
                    SnapshotRecord(
                        snapshot_id=str(meta.get("snapshot_id") or f"{bucket_dir.name}/{snap_dir.name}"),
                        phase_id=parsed_phase,
                        kind=kind,
                        created_at=created_at,
                        plan_id=str(meta.get("plan_id") or ""),
                        lapo_version=str(meta.get("lapo_version") or ""),
                        workspace_fingerprint=str(meta.get("workspace_fingerprint") or ""),
                        file_count=int(meta.get("file_count", 0)),
                        total_bytes=int(meta.get("total_bytes", 0)),
                        path=str(snap_dir),
                        note=str(meta.get("note") or ""),
                        date_str=date_str,
                        time_str=time_str,
                        session_finished=snap_finished,
                        resumable=snap_resumable,
                        active_phase_id=snap_active_phase,
                    )
                )
        records.sort(key=lambda r: (r.date_str, r.time_str, r.created_at), reverse=True)
        return records

    def preview_restore(self, snapshot_id: str) -> RestorePreview:
        return build_restore_preview(self, snapshot_id)

    def restore_snapshot(
        self,
        snapshot_id: str,
        *,
        delete_new_files: bool = True,
        create_pre_rollback: bool = True,
        allow_incomplete_recovery: bool = False,
    ) -> RestoreOutcome:
        return execute_journaled_restore(
            self,
            snapshot_id,
            delete_new_files=delete_new_files,
            create_pre_rollback=create_pre_rollback,
            allow_incomplete_recovery=allow_incomplete_recovery,
        )