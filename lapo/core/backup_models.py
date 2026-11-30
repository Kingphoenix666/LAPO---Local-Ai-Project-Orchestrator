"""
Shared constants, dataclasses, and snapshot-name identity parser for LAPO
Phase Milestone & Periodic Backups and Rollback / Roll-Forward.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple


SNAPSHOT_SCHEMA_VERSION = 1
SNAPSHOT_META_DIRNAME = ".lapo_snapshot"
SNAPSHOT_WORKSPACE_DIRNAME = "workspace"
SNAPSHOT_META_FILENAME = "snapshot_meta.json"
RESTORE_JOURNAL_FILENAME = "restore_journal.json"

ORCHESTRATOR_STATE_FILES: Tuple[str, ...] = (
    "phase_execution_plan.json",
    "locks.json",
    "repair_queue.json",
    "state.json",
    "journal.json",
    "pending_requests.json",
    "project_settings.json",
)

_PHASE_BUCKET_RE = re.compile(r"^phase(\d+)$", re.IGNORECASE)
_SNAPSHOT_FOLDER_RE = re.compile(
    r"^(backup|pre_rollback|stop_save)_(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})(?:_\d+)?$",
    re.IGNORECASE,
)


def parse_snapshot_identity(
    bucket_name: str,
    folder_name: str,
    *,
    fallback_phase_id: int = 0,
    fallback_created_at: str = "",
) -> Tuple[int, str, str, Optional[str]]:
    """
    Automatically extracts `(phase_id, date_str, time_str, inferred_kind)` from the
    standardized backup naming format:
        phase{N}/backup_YYYYMMDD_HHMMSS[_counter]
        pre_rollback/pre_rollback_YYYYMMDD_HHMMSS[_counter]
    Falls back to metadata values when a custom/legacy name does not match.
    """
    phase_id = int(fallback_phase_id)
    phase_match = _PHASE_BUCKET_RE.match(bucket_name.strip())
    if phase_match:
        phase_id = int(phase_match.group(1))

    date_str = ""
    time_str = ""
    inferred_kind: Optional[str] = None

    folder_match = _SNAPSHOT_FOLDER_RE.match(folder_name.strip())
    if folder_match:
        prefix, y, mo, d, hh, mm, ss = folder_match.groups()
        date_str = f"{y}-{mo}-{d}"
        time_str = f"{hh}:{mm}:{ss}"
        if prefix.lower() == "pre_rollback":
            inferred_kind = "pre_rollback"
        elif prefix.lower() == "stop_save":
            inferred_kind = "stop_save"
    elif fallback_created_at and "T" in fallback_created_at:
        parts = fallback_created_at.split("T", 1)
        date_str = parts[0][:10]
        time_str = parts[1][:8]

    return phase_id, date_str, time_str, inferred_kind


@dataclass
class SnapshotRecord:
    snapshot_id: str  # e.g. "phase1/backup_20261130_123050"
    phase_id: int
    kind: str  # "milestone" | "periodic" | "stop_save" | "pre_rollback"
    created_at: str
    plan_id: str
    lapo_version: str
    workspace_fingerprint: str
    file_count: int
    total_bytes: int
    path: str
    note: str = ""
    date_str: str = ""  # Auto-parsed YYYY-MM-DD from folder naming format
    time_str: str = ""  # Auto-parsed HH:MM:SS from folder naming format
    session_finished: bool = False
    resumable: bool = False
    active_phase_id: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class RestorePreview:
    snapshot_id: str
    phase_id: int
    kind: str
    created_at: str
    date_str: str = ""
    time_str: str = ""
    direction: str = "rollback"  # "rollback" | "rollforward" | "restore"
    files_to_overwrite: List[str] = field(default_factory=list)
    files_to_restore: List[str] = field(default_factory=list)
    files_to_delete: List[str] = field(default_factory=list)
    dirs_to_delete: List[str] = field(default_factory=list)
    unchanged_count: int = 0
    external_side_effects_notice: str = (
        "Restore (Rollback / Roll-Forward) updates workspace files, phase plan, and SHA-256 locks only. "
        "External side effects (installed packages, databases, remote APIs, system services) "
        "are NOT reversed automatically."
    )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class RestoreOutcome:
    snapshot_id: str
    pre_rollback_id: Optional[str]
    overwritten_count: int
    restored_count: int
    deleted_count: int
    state_files_restored: List[str]
    verified_hashes: int
    direction: str = "rollback"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)