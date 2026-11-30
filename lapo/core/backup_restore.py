"""
Bidirectional Rollback / Roll-Forward preview and crash-recoverable, journaled
restore execution (`restore_journal.json`) for `BackupManager`.
"""

from __future__ import annotations

import os
import shutil
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from lapo.core.backup_models import (
    ORCHESTRATOR_STATE_FILES,
    SNAPSHOT_META_DIRNAME,
    SNAPSHOT_WORKSPACE_DIRNAME,
    RestoreOutcome,
    RestorePreview,
    parse_snapshot_identity,
)
from lapo.models import atomic_write_json, read_json_safe, sha256_file, utc_now_iso


def infer_restore_direction(manager: Any, snap_dir: Path, meta: Dict[str, Any]) -> str:
    """
    Determines whether restoring `snap_dir` moves the workspace backward ('rollback')
    or forward ('rollforward') relative to the current orchestrator state on disk.
    """
    cur_plan = read_json_safe(manager.config.plan_file)
    snap_plan = read_json_safe(snap_dir / SNAPSHOT_META_DIRNAME / "phase_execution_plan.json")

    if isinstance(cur_plan, dict) and isinstance(snap_plan, dict):
        cur_completed = len(cur_plan.get("completed_phase_ids") or [])
        snap_completed = len(snap_plan.get("completed_phase_ids") or [])
        if snap_completed > cur_completed:
            return "rollforward"
        if snap_completed < cur_completed:
            return "rollback"

        cur_active = int(cur_plan.get("active_phase_id") or 0)
        snap_active = int(snap_plan.get("active_phase_id") or 0)
        if snap_active > cur_active:
            return "rollforward"
        if snap_active < cur_active:
            return "rollback"

    cur_state = read_json_safe(manager.config.state_file)
    snap_created = str(meta.get("created_at") or "")
    cur_ts = str(cur_state.get("timestamp") or "") if isinstance(cur_state, dict) else ""
    if snap_created and cur_ts:
        if snap_created > cur_ts:
            return "rollforward"
        if snap_created < cur_ts:
            return "rollback"

    if str(meta.get("kind") or "") == "pre_rollback":
        return "rollforward"
    return "rollback"


def build_restore_preview(manager: Any, snapshot_id: str) -> RestorePreview:
    """Compares the current workspace against `snapshot_id` and classifies exact file impact."""
    snap_dir, meta = manager._resolve_snapshot_dir(snapshot_id)
    snap_manifest: Dict[str, Dict[str, Any]] = dict(meta.get("file_manifest") or {})
    snap_dirs = set(meta.get("dirs") or [])

    cur_manifest, cur_dirs, _ = manager._scan_workspace()

    to_overwrite: List[str] = []
    to_restore: List[str] = []
    unchanged = 0

    for rel_f, snap_info in sorted(snap_manifest.items()):
        cur_info = cur_manifest.get(rel_f)
        if cur_info is None:
            to_restore.append(rel_f)
        elif cur_info.get("sha256") != snap_info.get("sha256"):
            to_overwrite.append(rel_f)
        else:
            unchanged += 1

    to_delete = sorted(rel_f for rel_f in cur_manifest.keys() if rel_f not in snap_manifest)
    dirs_to_delete = sorted(
        (d for d in cur_dirs if d not in snap_dirs),
        key=lambda p: p.count("/"),
        reverse=True,
    )

    parsed_phase, date_str, time_str, _ = parse_snapshot_identity(
        snap_dir.parent.name,
        snap_dir.name,
        fallback_phase_id=int(meta.get("phase_id", 0)),
        fallback_created_at=str(meta.get("created_at") or ""),
    )
    direction = infer_restore_direction(manager, snap_dir, meta)

    return RestorePreview(
        snapshot_id=str(meta.get("snapshot_id") or snapshot_id),
        phase_id=parsed_phase,
        kind=str(meta.get("kind") or "periodic"),
        created_at=str(meta.get("created_at") or ""),
        date_str=date_str,
        time_str=time_str,
        direction=direction,
        files_to_overwrite=to_overwrite,
        files_to_restore=to_restore,
        files_to_delete=to_delete,
        dirs_to_delete=dirs_to_delete,
        unchanged_count=unchanged,
    )


def execute_journaled_restore(
    manager: Any,
    snapshot_id: str,
    *,
    delete_new_files: bool = True,
    create_pre_rollback: bool = True,
    allow_incomplete_recovery: bool = False,
) -> RestoreOutcome:
    """
    Crash-recoverable, journaled Rollback or Roll-Forward:
      1. Refuse if an incomplete restore journal exists (unless recovering explicitly).
      2. Create an automatic `pre_rollback_YYYYMMDD_HHMMSS` safety snapshot.
      3. Stage target files in a temporary directory inside `.orchestrator/`.
      4. Persist `restore_journal.json` (`status="in_progress"`).
      5. Atomically apply file writes, optional deletions of extra files,
         and restore consistent `.orchestrator/` state (plan, locks, recovery).
      6. Verify SHA-256 of every restored file against the snapshot manifest.
      7. Mark journal completed and clean up temporary staging directory.
    """
    with manager._lock:
        if manager._busy_depth > 0:
            raise RuntimeError("Cannot restore while workspace tools or terminal commands are active.")

        incomplete = manager.inspect_incomplete_restore()
        if incomplete is not None and not allow_incomplete_recovery:
            raise RuntimeError(
                f"Incomplete restore detected (snapshot={incomplete.get('snapshot_id')}, "
                f"pre_rollback={incomplete.get('pre_rollback_id')}). "
                "Recover to pre_rollback or retry restore with allow_incomplete_recovery=True."
            )

        snap_dir, meta = manager._resolve_snapshot_dir(snapshot_id)
        preview = build_restore_preview(manager, snapshot_id)
        snap_ws_dir = snap_dir / SNAPSHOT_WORKSPACE_DIRNAME
        snap_meta_dir = snap_dir / SNAPSHOT_META_DIRNAME
        snap_manifest: Dict[str, Dict[str, Any]] = dict(meta.get("file_manifest") or {})

        pre_rollback_id: Optional[str] = None
        if create_pre_rollback:
            cur_plan = read_json_safe(manager.config.plan_file)
            cur_phase = (
                int(cur_plan.get("active_phase_id"))
                if isinstance(cur_plan, dict) and cur_plan.get("active_phase_id")
                else preview.phase_id
            )
            pre_rec = manager.create_snapshot(
                phase_id=cur_phase,
                kind="pre_rollback",
                skip_if_unchanged=False,
                note=f"Automatic safety snapshot before {preview.direction} to {preview.snapshot_id}",
            )
            pre_rollback_id = pre_rec.snapshot_id if pre_rec else None

        manager.config.ensure_orchestrator_dirs()
        stage_dir = manager.config.orchestrator_dir / f"_restore_stage_{uuid.uuid4().hex[:8]}"
        stage_dir.mkdir(parents=True, exist_ok=True)
        files_to_write = sorted(set(preview.files_to_overwrite) | set(preview.files_to_restore))

        for rel_f in files_to_write:
            src = snap_ws_dir / rel_f
            if not src.is_file():
                shutil.rmtree(stage_dir, ignore_errors=True)
                raise FileNotFoundError(f"Snapshot payload missing file: {rel_f}")
            staged = stage_dir / rel_f
            staged.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, staged)

        journal_payload = {
            "status": "in_progress",
            "direction": preview.direction,
            "snapshot_id": preview.snapshot_id,
            "pre_rollback_id": pre_rollback_id,
            "delete_new_files": bool(delete_new_files),
            "stage_dir": str(stage_dir),
            "planned_writes": files_to_write,
            "planned_deletes": list(preview.files_to_delete) if delete_new_files else [],
            "started_at": utc_now_iso(),
        }
        atomic_write_json(manager.restore_journal_path, journal_payload)

        ws_root = manager.config.workspace_dir.resolve()
        for rel_d in meta.get("dirs") or []:
            (ws_root / rel_d).mkdir(parents=True, exist_ok=True)

        for rel_f in files_to_write:
            staged = stage_dir / rel_f
            target = ws_root / rel_f
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(staged, target)

        deleted_count = 0
        if delete_new_files:
            for rel_f in preview.files_to_delete:
                target = ws_root / rel_f
                if target.is_file():
                    target.unlink()
                    deleted_count += 1
            for rel_d in preview.dirs_to_delete:
                d_path = ws_root / rel_d
                if d_path.is_dir():
                    try:
                        d_path.rmdir()
                    except OSError:
                        pass

        state_files_restored: List[str] = []
        for fname in ORCHESTRATOR_STATE_FILES:
            src_state = snap_meta_dir / fname
            dst_state = manager.config.orchestrator_dir / fname
            if src_state.is_file():
                tmp_state = manager.config.orchestrator_dir / f".{fname}.{uuid.uuid4().hex[:8]}.tmp"
                shutil.copy2(src_state, tmp_state)
                os.replace(tmp_state, dst_state)
                state_files_restored.append(fname)
            elif fname in ("locks.json", "repair_queue.json", "pending_requests.json") and dst_state.is_file():
                dst_state.unlink()

        verified_hashes = 0
        for rel_f in files_to_write:
            expected_sha = (snap_manifest.get(rel_f) or {}).get("sha256")
            actual_sha = sha256_file(ws_root / rel_f)
            if expected_sha and actual_sha != expected_sha:
                raise RuntimeError(
                    f"Restore hash verification failed for '{rel_f}' "
                    f"(expected {expected_sha[:12]}, got {actual_sha[:12]})."
                )
            verified_hashes += 1

        journal_payload["status"] = "completed"
        journal_payload["completed_at"] = utc_now_iso()
        atomic_write_json(manager.restore_journal_path, journal_payload)
        manager.clear_incomplete_restore_journal()
        shutil.rmtree(stage_dir, ignore_errors=True)

        manager._last_workspace_fingerprint = str(meta.get("workspace_fingerprint") or "")

        return RestoreOutcome(
            snapshot_id=preview.snapshot_id,
            pre_rollback_id=pre_rollback_id,
            overwritten_count=len(preview.files_to_overwrite),
            restored_count=len(preview.files_to_restore),
            deleted_count=deleted_count,
            state_files_restored=state_files_restored,
            verified_hashes=verified_hashes,
            direction=preview.direction,
        )