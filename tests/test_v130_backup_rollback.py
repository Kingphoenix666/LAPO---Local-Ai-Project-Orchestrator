"""
Unit & crash-simulation tests for LAPO v1.3.0 Stage 2:
- Atomic Phase Milestone & Periodic Snapshots (phase{N}/backup_YYYYMMDD_HHMMSS)
- Automatic Phase, Date & Time parsing from backup folder naming format
- Periodic dirty-check, Safe Boundary deferral (file tools & terminal), and milestone preservation
- WorkspaceTools isolation (hiding/blocking `backup/` and custom workspace backup roots)
- Bidirectional Phase Rollback AND Roll-Forward consistency (files + plan + SHA-256 locks)
- Trace-free permanent backup deletion (single/multi + empty bucket cleanup + incomplete journal guard)
- Crash simulations mid-snapshot and mid-restore (`restore_journal.json` detection & recovery)
- Orchestrator phase completion milestone creation + CLI `backups` / `restore` / `delete-backup`
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from lapo.cli import main as cli_main
from lapo.config import BackupConfig, RuntimeConfig
from lapo.core.backup_manager import (
    SNAPSHOT_META_DIRNAME,
    SNAPSHOT_META_FILENAME,
    BackupManager,
    parse_snapshot_identity,
)
from lapo.core.file_lock_manager import FileLockManager
from lapo.core.orchestrator import ProjectOrchestrator
from lapo.core.phase_manager import PhaseManager
from lapo.core.recovery_manager import RecoveryManager
from lapo.core.verification_manager import VerificationManager
from lapo.models import atomic_write_json
from lapo.tools.workspace_tools import WorkspaceTools


def _make_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    storage_mode: str = "lapo_data",
    custom_backup_dir: Path | None = None,
    max_periodic_per_phase: int = 20,
) -> RuntimeConfig:
    monkeypatch.setenv("LAPO_DATA_DIR", str(tmp_path / "lapo_data"))
    ws = tmp_path / "workspace"
    ws.mkdir(parents=True, exist_ok=True)
    cfg = RuntimeConfig(
        workspace_dir=ws,
        backup=BackupConfig(
            enabled=True,
            milestone_on_phase_end=True,
            periodic_enabled=True,
            periodic_interval_value=30,
            periodic_interval_unit="minutes",
            storage_mode=storage_mode,
            custom_backup_dir=custom_backup_dir,
            max_periodic_per_phase=max_periodic_per_phase,
        ),
    )
    cfg.ensure_orchestrator_dirs()
    return cfg


# ---------------------------------------------------------------------------
# 1. Auto-parsing Phase, Date & Time from standardized backup folder names
# ---------------------------------------------------------------------------
def test_parse_snapshot_identity_extracts_phase_date_and_time() -> None:
    phase_id, date_str, time_str, inferred = parse_snapshot_identity("phase3", "backup_20261130_120045")
    assert phase_id == 3
    assert date_str == "2026-11-30"
    assert time_str == "12:00:45"
    assert inferred is None

    # Counter suffix (same-second collision) parses cleanly
    phase_id2, date_str2, time_str2, _ = parse_snapshot_identity("phase12", "backup_20261201_091530_2")
    assert phase_id2 == 12
    assert date_str2 == "2026-12-01"
    assert time_str2 == "09:15:30"

    # Pre-rollback bucket preserves fallback phase and detects kind
    p_pre, d_pre, t_pre, k_pre = parse_snapshot_identity(
        "pre_rollback", "pre_rollback_20261130_141005", fallback_phase_id=2
    )
    assert p_pre == 2
    assert d_pre == "2026-11-30"
    assert t_pre == "14:10:05"
    assert k_pre == "pre_rollback"


# ---------------------------------------------------------------------------
# 2. Atomic snapshots, dirty check, retention & milestone preservation
# ---------------------------------------------------------------------------
def test_snapshot_layout_dirty_check_and_milestone_preservation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _make_config(tmp_path, monkeypatch, max_periodic_per_phase=2)
    (cfg.workspace_dir / "app.py").write_text("print('v1')\n", encoding="utf-8")

    mgr = BackupManager(cfg)

    # First milestone always created with YYYYMMDD_HHMMSS naming under phase1/
    m1 = mgr.create_snapshot(phase_id=1, kind="milestone", note="Phase 1 done")
    assert m1 is not None
    assert m1.snapshot_id.startswith("phase1/backup_")
    assert m1.file_count == 1
    assert len(m1.date_str) == 10 and "-" in m1.date_str
    assert len(m1.time_str) == 8 and ":" in m1.time_str

    # Periodic with no file changes -> skipped by dirty check
    p_skip = mgr.create_snapshot(phase_id=1, kind="periodic", skip_if_unchanged=True)
    assert p_skip is None

    # Milestone with no file changes -> ALWAYS created
    m2 = mgr.create_snapshot(phase_id=1, kind="milestone", skip_if_unchanged=False)
    assert m2 is not None
    assert m2.snapshot_id != m1.snapshot_id

    # Create 3 periodic snapshots with changing content -> retention keeps 2 periodic + BOTH milestones
    for i in range(3):
        (cfg.workspace_dir / "app.py").write_text(f"print('v{i + 2}')\n", encoding="utf-8")
        rec = mgr.create_snapshot(phase_id=1, kind="periodic", skip_if_unchanged=True)
        assert rec is not None

    all_snaps = mgr.list_snapshots(phase_id=1)
    milestones = [s for s in all_snaps if s.kind == "milestone"]
    periodics = [s for s in all_snaps if s.kind == "periodic"]
    assert len(milestones) == 2
    assert len(periodics) == 2


# ---------------------------------------------------------------------------
# 3. Safe Boundary deferral (file tools & active terminal commands)
# ---------------------------------------------------------------------------
def test_safe_boundary_defers_periodic_snapshot_until_busy_ends(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _make_config(tmp_path, monkeypatch)
    (cfg.workspace_dir / "main.py").write_text("x = 1\n", encoding="utf-8")
    mgr = BackupManager(cfg)

    mgr.begin_busy()
    assert mgr.is_busy is True
    deferred = mgr.check_and_run_periodic_if_due(phase_id=1, force_now=True)
    assert deferred is None
    assert len(mgr.list_snapshots()) == 0

    # Nested busy guard stays locked until matching end_busy
    mgr.begin_busy()
    mgr.end_busy()
    assert mgr.flush_pending_periodic() is None

    mgr.end_busy()
    assert mgr.is_busy is False
    flushed = mgr.flush_pending_periodic()
    assert flushed is not None
    assert flushed.kind == "periodic"
    assert len(mgr.list_snapshots()) == 1


# ---------------------------------------------------------------------------
# 4. WorkspaceTools hides & blocks `backup/` and custom workspace backup paths
# ---------------------------------------------------------------------------
def test_workspace_tools_hides_and_blocks_backup_directories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _make_config(tmp_path, monkeypatch, storage_mode="workspace")
    (cfg.workspace_dir / "src.py").write_text("SECRET_TOKEN = 'src_only'\n", encoding="utf-8")

    bkp_mgr = BackupManager(cfg)
    snap = bkp_mgr.create_snapshot(phase_id=1, kind="milestone")
    assert snap is not None
    assert (cfg.workspace_dir / "backup").is_dir()

    lock_mgr = FileLockManager(cfg)
    ver_mgr = VerificationManager(cfg)
    busy_events: list[str] = []
    tools = WorkspaceTools(
        config=cfg,
        lock_manager=lock_mgr,
        verification_manager=ver_mgr,
        on_busy_start=lambda: busy_events.append("start"),
        on_busy_end=lambda: busy_events.append("end"),
    )

    listing = json.loads(tools.execute("list_dir", {"path": "."}))
    assert "backup/" not in listing["entries"]
    assert "src.py" in listing["entries"]

    search = json.loads(tools.execute("search_text", {"query": "SECRET_TOKEN"}))
    assert len(search["matches"]) == 1
    assert search["matches"][0].startswith("src.py:")

    for tool_name, args in (
        ("read_file", {"path": f"backup/{snap.snapshot_id}/workspace/src.py"}),
        ("write_file", {"path": "backup/evil.txt", "content": "hacked"}),
        ("delete_file", {"path": "backup/evil.txt"}),
    ):
        res = json.loads(tools.execute(tool_name, args))
        assert "error" in res
        assert "Access denied" in res["error"]

    # Blocked mutating calls (write_file + delete_file) must still balance start/end via finally
    assert busy_events == ["start", "end", "start", "end"]
    busy_events.clear()

    write_res = json.loads(tools.execute("write_file", {"path": "ok.py", "content": "a = 1\n"}))
    assert write_res["status"] == "ok"
    assert busy_events == ["start", "end"]


# ---------------------------------------------------------------------------
# 5. Bidirectional Phase Rollback AND Roll-Forward consistency
# ---------------------------------------------------------------------------
def test_phase_rollback_and_rollforward_restore_files_plan_and_locks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _make_config(tmp_path, monkeypatch)
    pm = PhaseManager(cfg)
    lm = FileLockManager(cfg)
    bm = BackupManager(cfg)

    pm.create_plan(
        [
            {"name": "Phase 1", "prompt": "Build A"},
            {"name": "Phase 2", "prompt": "Build B"},
        ]
    )

    # Phase 1 state
    file_a = cfg.workspace_dir / "a.py"
    file_shared = cfg.workspace_dir / "shared.py"
    file_a.write_text("A = 'phase1'\n", encoding="utf-8")
    file_shared.write_text("SHARED = 1\n", encoding="utf-8")
    lm.commit_phase_locks(phase_id=1, explicit_files=["a.py"], file_dependencies={}, verification_status="passed")
    pm.advance_phase(summary="P1 done", locked_files=["a.py"], declared_dependencies={})

    snap_p1 = bm.create_snapshot(phase_id=1, kind="milestone", note="End of Phase 1")
    assert snap_p1 is not None

    # Phase 2 changes: modify shared.py, delete a.py (simulate corruption), add NewModule/c.py & b.py, lock b.py
    file_shared.write_text("SHARED = 2\n", encoding="utf-8")
    file_a.unlink()
    file_b = cfg.workspace_dir / "b.py"
    file_b.write_text("B = 'phase2'\n", encoding="utf-8")
    new_mod = cfg.workspace_dir / "NewModule" / "c.py"
    new_mod.parent.mkdir(parents=True, exist_ok=True)
    new_mod.write_text("C = 'new'\n", encoding="utf-8")
    lm.commit_phase_locks(phase_id=2, explicit_files=["b.py"], file_dependencies={}, verification_status="passed")
    pm.advance_phase(summary="P2 done", locked_files=["b.py"], declared_dependencies={})
    assert pm.plan is not None and pm.plan.is_finished

    # Preview accurately classifies direction as rollback + overwrite/restore/delete
    preview = bm.preview_restore(snap_p1.snapshot_id)
    assert preview.direction == "rollback"
    assert preview.phase_id == 1
    assert preview.files_to_overwrite == ["shared.py"]
    assert preview.files_to_restore == ["a.py"]
    assert preview.files_to_delete == ["NewModule/c.py", "b.py"]
    assert preview.dirs_to_delete == ["NewModule"]

    # Execute rollback to Phase 1
    outcome = bm.restore_snapshot(snap_p1.snapshot_id, delete_new_files=True, create_pre_rollback=True)
    assert outcome.direction == "rollback"
    assert outcome.pre_rollback_id is not None
    assert outcome.pre_rollback_id.startswith("pre_rollback/pre_rollback_")
    assert outcome.overwritten_count == 1
    assert outcome.restored_count == 1
    assert outcome.deleted_count == 2
    assert outcome.verified_hashes == 2
    assert not bm.has_incomplete_restore()

    assert file_a.read_text(encoding="utf-8") == "A = 'phase1'\n"
    assert file_shared.read_text(encoding="utf-8") == "SHARED = 1\n"
    assert not file_b.exists()
    assert not new_mod.exists()
    assert not (cfg.workspace_dir / "NewModule").exists()

    reloaded_plan = PhaseManager(cfg).load()
    assert reloaded_plan is not None
    assert reloaded_plan.is_finished is False
    assert reloaded_plan.active_phase_id == 2
    assert reloaded_plan.completed_phase_ids == [1]

    reloaded_lm = FileLockManager(cfg)
    assert [entry.path for entry in reloaded_lm.list_locks()] == ["a.py"]
    assert reloaded_lm.verify_integrity() == []

    # Now Roll-Forward using the automatic pre_rollback snapshot back to Phase 2!
    fwd_preview = bm.preview_restore(outcome.pre_rollback_id)
    assert fwd_preview.direction == "rollforward"
    assert fwd_preview.files_to_overwrite == ["shared.py"]
    assert sorted(fwd_preview.files_to_restore) == ["NewModule/c.py", "b.py"]
    assert fwd_preview.files_to_delete == ["a.py"]

    fwd_outcome = bm.restore_snapshot(outcome.pre_rollback_id, delete_new_files=True, create_pre_rollback=False)
    assert fwd_outcome.direction == "rollforward"
    assert file_shared.read_text(encoding="utf-8") == "SHARED = 2\n"
    assert file_b.read_text(encoding="utf-8") == "B = 'phase2'\n"
    assert new_mod.read_text(encoding="utf-8") == "C = 'new'\n"
    assert not file_a.exists()

    fwd_plan = PhaseManager(cfg).load()
    assert fwd_plan is not None and fwd_plan.is_finished is True
    assert sorted(e.path for e in FileLockManager(cfg).list_locks()) == ["a.py", "b.py"]


# ---------------------------------------------------------------------------
# 6. Trace-free permanent snapshot deletion & incomplete-restore safety guard
# ---------------------------------------------------------------------------
def test_delete_snapshot_removes_all_traces_and_guards_incomplete_journal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _make_config(tmp_path, monkeypatch)
    (cfg.workspace_dir / "file.txt").write_text("phase1\n", encoding="utf-8")
    bm = BackupManager(cfg)

    s1 = bm.create_snapshot(phase_id=1, kind="milestone")
    (cfg.workspace_dir / "file.txt").write_text("phase2\n", encoding="utf-8")
    s2 = bm.create_snapshot(phase_id=2, kind="milestone")
    assert s1 is not None and s2 is not None

    # Delete Phase 1 snapshot -> directory & empty phase1/ bucket removed with zero trace
    receipt = bm.delete_snapshot(s1.snapshot_id)
    assert receipt["deleted"] is True
    assert receipt["phase_id"] == 1
    assert receipt["freed_bytes"] > 0
    assert not Path(s1.path).exists()
    assert not (bm.backup_root / "phase1").exists()

    remaining = bm.list_snapshots()
    assert [r.snapshot_id for r in remaining] == [s2.snapshot_id]
    with pytest.raises(FileNotFoundError):
        bm.preview_restore(s1.snapshot_id)

    # Guard: snapshot referenced by an active incomplete restore_journal.json cannot be deleted
    atomic_write_json(
        bm.restore_journal_path,
        {
            "status": "in_progress",
            "snapshot_id": s2.snapshot_id,
            "pre_rollback_id": None,
        },
    )
    with pytest.raises(RuntimeError, match="incomplete restore journal"):
        bm.delete_snapshot(s2.snapshot_id)

    bm.clear_incomplete_restore_journal()
    bm.delete_snapshot(s2.snapshot_id)
    assert bm.list_snapshots() == []


# ---------------------------------------------------------------------------
# 7. Crash simulations: mid-snapshot AND mid-restore (`restore_journal.json`)
# ---------------------------------------------------------------------------
def test_crash_mid_snapshot_leaves_no_partial_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _make_config(tmp_path, monkeypatch)
    (cfg.workspace_dir / "one.py").write_text("1\n", encoding="utf-8")
    (cfg.workspace_dir / "two.py").write_text("2\n", encoding="utf-8")
    bm = BackupManager(cfg)

    orig_copy2 = shutil.copy2
    calls = {"n": 0}

    def _failing_copy2(src, dst, *args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError("Simulated power loss mid-snapshot")
        return orig_copy2(src, dst, *args, **kwargs)

    monkeypatch.setattr(shutil, "copy2", _failing_copy2)

    with pytest.raises(OSError, match="Simulated power loss"):
        bm.create_snapshot(phase_id=1, kind="milestone")

    assert bm.list_snapshots() == []
    phase_dir = bm.backup_root / "phase1"
    if phase_dir.is_dir():
        assert list(phase_dir.iterdir()) == []


def test_crash_mid_restore_blocks_resume_and_allows_pre_rollback_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _make_config(tmp_path, monkeypatch)
    bm = BackupManager(cfg)
    (cfg.workspace_dir / "data.txt").write_text("v1\n", encoding="utf-8")
    s1 = bm.create_snapshot(phase_id=1, kind="milestone")
    assert s1 is not None

    (cfg.workspace_dir / "data.txt").write_text("v2_before_crash\n", encoding="utf-8")
    pre = bm.create_snapshot(phase_id=1, kind="pre_rollback")
    assert pre is not None

    (cfg.workspace_dir / "data.txt").write_text("HALF_WRITTEN_CORRUPT", encoding="utf-8")
    atomic_write_json(
        bm.restore_journal_path,
        {
            "status": "in_progress",
            "snapshot_id": s1.snapshot_id,
            "pre_rollback_id": pre.snapshot_id,
            "delete_new_files": True,
        },
    )

    rec = RecoveryManager(cfg)
    insp = rec.inspect_workspace()
    assert insp.can_resume is False
    assert insp.incomplete_restore is not None
    assert "Incomplete rollback" in insp.reason

    orch = ProjectOrchestrator(cfg)
    with pytest.raises(RuntimeError, match="incomplete rollback"):
        orch.run(raw_phases=[{"name": "P1", "prompt": "x"}], resume=False)

    with pytest.raises(RuntimeError, match="Incomplete restore detected"):
        bm.restore_snapshot(s1.snapshot_id)

    recovered = bm.restore_snapshot(
        pre.snapshot_id,
        delete_new_files=True,
        create_pre_rollback=False,
        allow_incomplete_recovery=True,
    )
    assert recovered.snapshot_id == pre.snapshot_id
    assert not bm.has_incomplete_restore()
    assert (cfg.workspace_dir / "data.txt").read_text(encoding="utf-8") == "v2_before_crash\n"


# ---------------------------------------------------------------------------
# 8. Orchestrator phase completion creates Milestone Snapshot after Verify & Lock
# ---------------------------------------------------------------------------
def test_orchestrator_phase_gate_creates_consistent_milestone_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = _make_config(tmp_path, monkeypatch)
    orch = ProjectOrchestrator(cfg)
    orch.phase_manager.create_plan(
        [
            {"name": "Phase 1", "prompt": "Create module", "verification_commands": []},
            {"name": "Phase 2", "prompt": "Extend module", "verification_commands": []},
        ]
    )
    (cfg.workspace_dir / "mod.py").write_text("VALUE = 42\n", encoding="utf-8")
    orch.phase_manager.record_modified_file("mod.py")

    res = orch._handle_complete_phase_gate({"summary": "Phase 1 complete", "files_to_lock": ["mod.py"]})
    assert res["accepted"] is True
    assert res["project_finished"] is False
    snap_id = res.get("milestone_snapshot_id")
    assert snap_id and snap_id.startswith("phase1/backup_")

    snap_dir = orch.backup_manager.backup_root / snap_id
    meta = json.loads((snap_dir / SNAPSHOT_META_DIRNAME / SNAPSHOT_META_FILENAME).read_text(encoding="utf-8"))
    assert meta["kind"] == "milestone"
    assert "phase_execution_plan.json" in meta["state_files"]
    assert "locks.json" in meta["state_files"]
    assert "mod.py" in meta["file_manifest"]


# ---------------------------------------------------------------------------
# 9. CLI `backups`, `restore`, and `delete-backup` end-to-end + Dialog import
# ---------------------------------------------------------------------------
def test_cli_backups_restore_and_delete_backup_end_to_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg = _make_config(tmp_path, monkeypatch)
    cfg.save_project_settings()
    target_file = cfg.workspace_dir / "hello.txt"
    target_file.write_text("original\n", encoding="utf-8")

    bm = BackupManager(cfg)
    snap = bm.create_snapshot(phase_id=1, kind="milestone")
    assert snap is not None

    target_file.write_text("changed\n", encoding="utf-8")
    extra = cfg.workspace_dir / "extra.txt"
    extra.write_text("new file\n", encoding="utf-8")

    # `lapo backups --json`
    capsys.readouterr()
    assert cli_main(["backups", "--workspace", str(cfg.workspace_dir), "--json"]) == 0
    bkp_json = json.loads(capsys.readouterr().out)
    assert len(bkp_json["snapshots"]) == 1
    assert bkp_json["snapshots"][0]["snapshot_id"] == snap.snapshot_id
    assert bkp_json["snapshots"][0]["phase_id"] == 1
    assert bkp_json["snapshots"][0]["date_str"] == snap.date_str
    assert bkp_json["snapshots"][0]["time_str"] == snap.time_str

    # `lapo restore --preview-only --json`
    assert (
        cli_main(
            [
                "restore",
                "--workspace",
                str(cfg.workspace_dir),
                "--snapshot",
                snap.snapshot_id,
                "--preview-only",
                "--json",
            ]
        )
        == 0
    )
    prev_json = json.loads(capsys.readouterr().out)
    assert prev_json["files_to_overwrite"] == ["hello.txt"]
    assert prev_json["files_to_delete"] == ["extra.txt"]
    assert target_file.read_text(encoding="utf-8") == "changed\n"

    # `lapo restore --yes --json`
    assert (
        cli_main(
            [
                "restore",
                "--workspace",
                str(cfg.workspace_dir),
                "--snapshot",
                snap.snapshot_id,
                "--yes",
                "--json",
            ]
        )
        == 0
    )
    out_json = json.loads(capsys.readouterr().out)
    assert out_json["overwritten_count"] == 1
    assert out_json["deleted_count"] == 1
    assert target_file.read_text(encoding="utf-8") == "original\n"
    assert not extra.exists()

    # `lapo delete-backup --yes --json` removes both original and pre_rollback cleanly
    pre_id = out_json["pre_rollback_id"]
    assert (
        cli_main(
            [
                "delete-backup",
                "--workspace",
                str(cfg.workspace_dir),
                "--snapshot",
                snap.snapshot_id,
                pre_id,
                "--yes",
                "--json",
            ]
        )
        == 0
    )
    del_json = json.loads(capsys.readouterr().out)
    assert del_json["deleted_count"] == 2
    assert del_json["total_freed_bytes"] > 0
    assert bm.list_snapshots() == []


def test_rollback_dialog_importable() -> None:
    from lapo.ui.rollback_dialog import RollbackDialog

    assert RollbackDialog is not None