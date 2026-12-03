"""
Authoritative Phase Completion Gate for LAPO.
Enforces live user request resolution, repair-queue verification, automated/manual phase
verification, atomic SHA-256 file locking, phase advancement, and atomic Milestone Snapshots.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from lapo.events import EventType
from lapo.models import PhaseStatus, utc_now_iso


def execute_phase_completion_gate(orch: Any, args: Dict[str, Any]) -> Dict[str, Any]:
    """Evaluates and commits a `complete_phase` request on behalf of `ProjectOrchestrator`."""
    active = orch.phase_manager.get_active_phase()
    summary = str(args.get("summary") or "").strip()
    files_to_lock = [str(f).strip() for f in (args.get("files_to_lock") or []) if str(f).strip()]
    raw_deps = args.get("file_dependencies") or {}
    resolved_ids = [str(rid).strip() for rid in (args.get("resolved_request_ids") or []) if str(rid).strip()]

    # 0. Block closure if an audit/verify phase had unauthorized terminal workspace mutations
    violations = list(getattr(orch, "_audit_violations", []) or [])
    if violations:
        orch.events.emit(
            EventType.LOG,
            f"[GATE REJECTED Phase {active.id}] Unauthorized workspace mutation(s) detected in {active.phase_mode} mode.",
            level="error",
        )
        return {
            "accepted": False,
            "reason": "AUDIT_MODE_VIOLATION",
            "message": (
                f"Phase cannot close because {len(violations)} unauthorized workspace mutation(s) occurred "
                f"via terminal in phase_mode='{active.phase_mode}'. Revert unauthorized changes or review before closing."
            ),
            "violations": violations,
        }

    # 1. Check live user requests targeting this phase BEFORE allowing closure
    accepted_ids, remaining_reqs = orch.live_request_manager.acknowledge_requests(active.id, resolved_ids)
    if remaining_reqs:
        unaddressed = [{"request_id": r.request_id, "prompt": r.prompt} for r in remaining_reqs]
        orch.events.emit(
            EventType.LOG,
            f"[GATE REJECTED Phase {active.id}] {len(remaining_reqs)} unresolved live user request(s): "
            f"{[r.request_id for r in remaining_reqs]}",
            level="warning",
        )
        return {
            "accepted": False,
            "reason": "UNRESOLVED_LIVE_USER_REQUESTS",
            "message": (
                "Phase cannot close while live user requests for this phase remain unresolved. "
                "Address each request below, verify your changes, and call `complete_phase` again "
                "with their exact `request_id`s in `resolved_request_ids`."
            ),
            "unresolved_requests": unaddressed,
            "acknowledged_ids": accepted_ids,
        }

    # 2. Check previous-phase repair obligations
    repair_obligations = orch.lock_manager.list_repair_queue()
    for obligation in repair_obligations:
        owner_phase = orch.phase_manager.get_phase_by_id(obligation.owner_phase_id)
        owner_cmds = list(owner_phase.verification_commands) if owner_phase else []

        orch.events.emit(
            EventType.LOG,
            f"[REPAIR GATE] Verifying repaired file '{obligation.path}' against Phase {obligation.owner_phase_id}...",
        )
        repair_suite = orch.verification_manager.run_phase_checks(
            obligation.owner_phase_id,
            owner_cmds,
            modified_files=[obligation.path],
        )
        orch.phase_manager.record_verification(obligation.owner_phase_id, repair_suite.to_dict())

        if repair_suite.status == "failed":
            orch.events.emit(
                EventType.LOG,
                f"[GATE REJECTED Phase {active.id}] Repair verification failed for '{obligation.path}'.",
                level="error",
            )
            return {
                "accepted": False,
                "reason": "REPAIR_VERIFICATION_FAILED",
                "message": (
                    f"Repaired file '{obligation.path}' failed owning Phase {obligation.owner_phase_id} "
                    "verification checks. Fix the issue and try again."
                ),
                "verification": repair_suite.to_dict(),
            }

        if repair_suite.status == "manual_required" and orch.approval_callback and owner_phase:
            approved, note = orch.approval_callback(owner_phase, repair_suite)
            if not approved:
                return {
                    "accepted": False,
                    "reason": "REPAIR_MANUAL_APPROVAL_REJECTED",
                    "message": f"User rejected repair of '{obligation.path}': {note}",
                }
            orch.lock_manager.relock_repaired_file(obligation.path, verification_status="manual_approved")
        else:
            orch.lock_manager.relock_repaired_file(obligation.path, verification_status="passed")

    # 3. Run active phase verification suite (custom commands OR unattended smart auto-verifier)
    plan_obj = getattr(orch.phase_manager, "plan", None)
    remaining_after = (
        [p.id for p in plan_obj.phases if p.id not in plan_obj.completed_phase_ids and p.id != active.id]
        if plan_obj is not None
        else []
    )
    is_final_phase = len(remaining_after) == 0
    suite = orch.verification_manager.run_phase_checks(
        active.id,
        active.verification_commands,
        modified_files=active.created_or_modified_files,
        is_final_phase=is_final_phase,
    )
    if suite.status == "failed":
        orch.phase_manager.record_verification(active.id, suite.to_dict())
        failed_details = [
            f"{r.command} (exit {r.exit_code}): {(r.stderr or r.stdout).strip()[:160]}"
            for r in suite.command_results
            if not r.passed
        ]
        orch.events.emit(
            EventType.LOG,
            f"[GATE REJECTED Phase {active.id}] Verification failed: {'; '.join(failed_details)}",
            level="error",
        )
        return {
            "accepted": False,
            "reason": "VERIFICATION_FAILED",
            "message": "Phase verification failed. Fix the reported errors before calling `complete_phase` again.",
            "verification": suite.to_dict(),
        }

    verification_label = "passed" if active.verification_commands else "auto_verified"
    if suite.status == "manual_required":
        orch.phase_manager.set_phase_status(active.id, PhaseStatus.AWAITING_APPROVAL)
        if orch.approval_callback is not None:
            orch.events.emit(
                EventType.STATUS,
                f"Phase {active.id} awaiting manual user approval...",
                level="warning",
            )
            approved, note = orch.approval_callback(active, suite)
            if not approved:
                orch.phase_manager.set_phase_status(active.id, PhaseStatus.ACTIVE)
                return {
                    "accepted": False,
                    "reason": "MANUAL_APPROVAL_REJECTED",
                    "message": f"User did not approve Phase {active.id} yet. Feedback: {note or 'Revise outputs.'}",
                }
            suite.manual_approved = True
            suite.status = "manual_approved"
            verification_label = "manual_approved"
        else:
            orch.usage_ledger.record_unverified_item(
                f"Phase {active.id} ({active.name}) had no automated verification commands and no interactive approver."
            )
            verification_label = "unverified_no_commands"

    orch.phase_manager.record_verification(active.id, suite.to_dict())

    # 4. Commit file locks atomically
    explicit_lock_list = list(set(files_to_lock) | set(active.created_or_modified_files))
    dep_map: Dict[str, List[str]] = {}
    if isinstance(raw_deps, dict):
        for k, v in raw_deps.items():
            if isinstance(v, list):
                dep_map[str(k)] = [str(x) for x in v]

    newly_locked = orch.lock_manager.commit_phase_locks(
        phase_id=active.id,
        explicit_files=explicit_lock_list,
        file_dependencies=dep_map,
        verification_status=verification_label,
    )

    # 5. Advance phase manifest
    finished, next_phase = orch.phase_manager.advance_phase(
        summary=summary or f"Completed Phase {active.id}",
        locked_files=newly_locked,
        declared_dependencies=dep_map,
    )
    orch.lock_manager.reset_session_reads()
    term_runner = getattr(orch.verification_manager, "terminal_runner", None)
    if term_runner is not None and hasattr(term_runner, "clear_low_risk_auto_approve"):
        term_runner.clear_low_risk_auto_approve(active.id)
    orch._phase_transitioned_this_turn = True
    orch._project_finished = finished

    # 6. Persist consistent post-lock state & capture atomic Phase Milestone Snapshot
    plan = orch.phase_manager.plan
    if plan is not None:
        orch.recovery_manager.save_state(
            {
                "timestamp": utc_now_iso(),
                "plan_id": plan.plan_id,
                "active_phase_id": next_phase.id if next_phase else active.id,
                "active_phase_name": next_phase.name if next_phase else active.name,
                "completed_phase_ids": list(plan.completed_phase_ids),
                "last_completed_phase_id": active.id,
                "verification_status": verification_label,
            }
        )

    # Persist a clean next-phase starting journal BEFORE taking the milestone snapshot
    # so restoring an intermediate milestone resumes cleanly at step 0 of the next phase.
    if not finished and hasattr(orch, "_build_fresh_phase_messages"):
        try:
            if not getattr(orch, "_system_prompt", ""):
                orch._system_prompt = orch.phase_manager.build_system_prompt(orch.config.tool_protocol)
            fresh_msgs = orch._build_fresh_phase_messages()
            orch.recovery_manager.save_journal(fresh_msgs)
        except Exception:
            pass
    milestone_snapshot_id: Optional[str] = None
    if orch.config.backup.enabled and orch.config.backup.milestone_on_phase_end:
        try:
            if finished:
                milestone_note = (
                    f"Phase {active.id} ({active.name}) completed ({verification_label}) [Project Finished]"
                )
            else:
                assert next_phase is not None
                milestone_note = (
                    f"Phase {active.id} ({active.name}) completed ({verification_label}) "
                    f"-> Ready for Phase {next_phase.id}"
                )
            rec = orch.backup_manager.create_snapshot(
                phase_id=active.id,
                kind="milestone",
                skip_if_unchanged=False,
                note=milestone_note,
            )
            if rec is not None:
                milestone_snapshot_id = rec.snapshot_id
        except Exception as err:
            orch.events.emit(
                EventType.BACKUP_WARNING,
                f"[BACKUP WARNING] Failed to create Phase {active.id} milestone snapshot: {err}",
                level="warning",
            )

    if finished:
        orch.events.emit(
            EventType.PHASE_CHANGED,
            f"Phase {active.id} accepted ({verification_label}). All phases completed!",
            data={
                "completed_phase_id": active.id,
                "finished": True,
                "milestone_snapshot_id": milestone_snapshot_id,
            },
            level="success",
        )
        res_done: Dict[str, Any] = {
            "accepted": True,
            "project_finished": True,
            "locked_files": newly_locked,
            "verification_status": verification_label,
            "message": "All phases completed and accepted by Orchestrator.",
        }
        if milestone_snapshot_id:
            res_done["milestone_snapshot_id"] = milestone_snapshot_id
        return res_done

    assert next_phase is not None
    orch.events.emit(
        EventType.PHASE_CHANGED,
        f"Phase {active.id} accepted ({verification_label}) -> Transitioned to Phase {next_phase.id}: {next_phase.name}",
        data={
            "completed_phase_id": active.id,
            "active_phase_id": next_phase.id,
            "active_phase_name": next_phase.name,
            "finished": False,
            "milestone_snapshot_id": milestone_snapshot_id,
        },
        level="success",
    )
    res_next: Dict[str, Any] = {
        "accepted": True,
        "project_finished": False,
        "locked_files": newly_locked,
        "verification_status": verification_label,
        "next_phase_id": next_phase.id,
        "next_phase_name": next_phase.name,
        "message": f"Phase {active.id} completed. Orchestrator is now handing off Phase {next_phase.id}.",
    }
    if milestone_snapshot_id:
        res_next["milestone_snapshot_id"] = milestone_snapshot_id
    return res_next