"""
Snapshot Browser, Rollback / Roll-Forward & Backup Manager dialog for LAPO.
Features native Maximize window button, Zebra-striped sortable Treeview with horizontal
scrolling and Excel-like column auto-fit, Read-Only mid-run inspection mode,
and integrated `Rollback & Resume` workflow.
"""
from __future__ import annotations
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Callable, Dict, List, Optional
from lapo.config import RuntimeConfig
from lapo.core.backup_manager import BackupManager, RestoreOutcome, RestorePreview, SnapshotRecord
from lapo.models import read_json_safe
from lapo.ui.theme_manager import ThemeManager
from lapo.ui.treeview_helpers import TreeviewEnhancer, attach_tree_scrollbars
class RollbackDialog(tk.Toplevel):
    """Modal dialog for inspecting, restoring (Rollback / Roll-Forward), and deleting snapshots."""
    def __init__(
        self,
        parent: tk.Misc,
        theme_manager: ThemeManager,
        config: RuntimeConfig,
        on_restored: Optional[Callable[[RestoreOutcome], None]] = None,
        read_only: bool = False,
    ) -> None:
        super().__init__(parent)
        self.theme = theme_manager
        self.config = config
        self.backup_manager = BackupManager(config)
        self._on_restored = on_restored
        self.read_only = bool(read_only)
        self._snapshots_by_id: Dict[str, SnapshotRecord] = {}
        self._current_preview: Optional[RestorePreview] = None
        self.outcome: Optional[RestoreOutcome] = None
        self.resume_requested: bool = False
        self.var_summary = tk.StringVar(value="")
        self.var_incomplete_banner = tk.StringVar(value="")
        self.var_delete_new = tk.BooleanVar(value=True)
        self.var_filter_phase = tk.StringVar(value="All Phases")
        title_suffix = " (Read-Only Inspector While Running)" if self.read_only else ""
        self.title(f"LAPO \u2014 Backups & Rollback Manager{title_suffix}")
        self.theme.style_toplevel(self)
        # Do NOT call transient(parent) so native Windows Maximize button stays enabled
        self.grab_set()
        width, height = 980, 690
        self.minsize(820, 580)
        self._center_on_parent(parent, width, height)
        self._build_ui()
        self._refresh_snapshots()
        self.bind("<Escape>", lambda _e: self.destroy())
        self.protocol("WM_DELETE_WINDOW", self.destroy)
    def _center_on_parent(self, parent: tk.Misc, width: int, height: int) -> None:
        try:
            parent.update_idletasks()
            px = parent.winfo_rootx()
            py = parent.winfo_rooty()
            pw = parent.winfo_width()
            ph = parent.winfo_height()
            x = max(20, px + (pw - width) // 2)
            y = max(20, py + (ph - height) // 2)
        except Exception:
            x, y = 80, 60
        self.geometry(f"{width}x{height}+{x}+{y}")
    def _build_ui(self) -> None:
        footer = ttk.Frame(self, padding=(12, 8, 12, 10))
        footer.pack(side="bottom", fill="x")
        ttk.Separator(self, orient="horizontal").pack(side="bottom", fill="x")
        self.chk_delete_new = ttk.Checkbutton(
            footer,
            text="Delete extra files/folders not in target snapshot",
            variable=self.var_delete_new,
            style="Bg.TCheckbutton",
        )
        self.chk_delete_new.pack(side="left")
        ttk.Button(footer, text="Close", command=self.destroy).pack(side="right")
        self.btn_rollback_resume = ttk.Button(
            footer,
            text="\u25b6 Rollback & Resume",
            style="Success.TButton",
            command=lambda: self._execute_restore(resume_after=True),
            state="disabled",
        )
        self.btn_rollback_resume.pack(side="right", padx=(0, 8))
        self.btn_restore = ttk.Button(
            footer,
            text="\u21ba Rollback Only",
            style="Accent.TButton",
            command=lambda: self._execute_restore(resume_after=False),
            state="disabled",
        )
        self.btn_restore.pack(side="right", padx=(0, 8))
        self.btn_delete = ttk.Button(
            footer,
            text="\U0001f5d1 Delete Backup",
            style="Danger.TButton",
            command=self._execute_delete,
            state="disabled",
        )
        self.btn_delete.pack(side="right", padx=(0, 8))
        if self.read_only:
            self.chk_delete_new.configure(state="disabled")
            ttk.Label(
                footer,
                text="Read-only inspection while running (Stop session to Restore or Delete).",
                style="BgMuted.TLabel",
            ).pack(side="left", padx=(12, 0))
        header = ttk.Frame(self, padding=(12, 10, 12, 4))
        header.pack(side="top", fill="x")
        ttk.Label(header, text="Backup Manager \u2014 Rollback, Roll-Forward & Cleanup", style="Title.TLabel").pack(
            side="left"
        )
        ttk.Label(header, textvariable=self.var_summary, style="BgMuted.TLabel").pack(side="right")
        self.incomplete_frame = ttk.Frame(self, style="Card.TFrame", padding=(10, 8))
        self.lbl_incomplete = ttk.Label(
            self.incomplete_frame,
            textvariable=self.var_incomplete_banner,
            style="Danger.TLabel",
            wraplength=700,
            justify="left",
        )
        self.lbl_incomplete.pack(side="left", fill="x", expand=True)
        self.btn_recover_pre = ttk.Button(
            self.incomplete_frame,
            text="Recover to pre_rollback",
            style="Warning.TButton",
            command=self._recover_to_pre_rollback,
        )
        self.btn_recover_pre.pack(side="right", padx=(8, 0))
        toolbar = ttk.Frame(self, padding=(12, 4, 12, 6))
        toolbar.pack(side="top", fill="x")
        ttk.Label(toolbar, text="Filter:", style="Bg.TLabel").pack(side="left", padx=(0, 4))
        self.combo_phase = ttk.Combobox(
            toolbar,
            textvariable=self.var_filter_phase,
            values=("All Phases",),
            state="readonly",
            width=16,
        )
        self.combo_phase.pack(side="left", padx=(0, 8))
        self.combo_phase.bind("<<ComboboxSelected>>", lambda _e: self._populate_tree())
        ttk.Button(toolbar, text="\U0001f504 Refresh", command=self._refresh_snapshots).pack(side="left", padx=(0, 6))
        self.btn_manual_snap = ttk.Button(
            toolbar,
            text="\U0001f4f8 Take Manual Snapshot Now",
            style="Success.TButton",
            command=self._take_manual_snapshot,
            state="disabled" if self.read_only else "normal",
        )
        self.btn_manual_snap.pack(side="left")
        ttk.Label(
            toolbar,
            text=f"Root: {self.backup_manager.backup_root}",
            style="BgMuted.TLabel",
        ).pack(side="right")
        paned = ttk.PanedWindow(self, orient="vertical")
        paned.pack(fill="both", expand=True, padx=12, pady=(2, 6))
        top_frame = ttk.LabelFrame(
            paned,
            text=" Available Backups (Click headers to sort \u00b7 Double-click column border to auto-fit) ",
            padding=6,
        )
        paned.add(top_frame, weight=50)
        cols = ("phase", "date", "time", "kind", "files", "size", "snapshot_id", "note")
        self.tree = ttk.Treeview(top_frame, columns=cols, show="headings", selectmode="extended", height=10)
        self.tree.heading("phase", text="Phase")
        self.tree.heading("date", text="Date")
        self.tree.heading("time", text="Time")
        self.tree.heading("kind", text="Type")
        self.tree.heading("files", text="Files")
        self.tree.heading("size", text="Size")
        self.tree.heading("snapshot_id", text="Backup ID")
        self.tree.heading("note", text="Note")
        self.tree.column("phase", width=75, minwidth=55, stretch=False, anchor="center")
        self.tree.column("date", width=95, minwidth=80, stretch=False, anchor="center")
        self.tree.column("time", width=80, minwidth=70, stretch=False, anchor="center")
        self.tree.column("kind", width=105, minwidth=80, stretch=False, anchor="center")
        self.tree.column("files", width=55, minwidth=45, stretch=False, anchor="e")
        self.tree.column("size", width=80, minwidth=65, stretch=False, anchor="e")
        self.tree.column("snapshot_id", width=250, minwidth=150, stretch=False, anchor="w")
        self.tree.column("note", width=360, minwidth=160, stretch=True, anchor="w")
        attach_tree_scrollbars(top_frame, self.tree)
        self.tree_enhancer = TreeviewEnhancer(self.tree, theme_manager=self.theme)
        self.tree.bind("<<TreeviewSelect>>", self._on_snapshot_selected)
        bottom_frame = ttk.LabelFrame(paned, text=" Action Preview (Exact Impact Before Confirmation) ", padding=6)
        paned.add(bottom_frame, weight=50)
        self.preview_text = tk.Text(bottom_frame, wrap="word", font=("Consolas", 9), state="disabled")
        self.theme.style_text_widget(self.preview_text)
        p_vsb = ttk.Scrollbar(bottom_frame, orient="vertical", command=self.preview_text.yview)
        self.preview_text.configure(yscrollcommand=p_vsb.set)
        self.preview_text.pack(side="left", fill="both", expand=True)
        p_vsb.pack(side="right", fill="y")
    def _set_preview_text(self, text: str) -> None:
        self.preview_text.configure(state="normal")
        self.preview_text.delete("1.0", "end")
        self.preview_text.insert("1.0", text)
        self.preview_text.configure(state="disabled")
    def _refresh_snapshots(self) -> None:
        incomplete = self.backup_manager.inspect_incomplete_restore()
        if incomplete is not None:
            pre_id = incomplete.get("pre_rollback_id") or "(none)"
            target_id = incomplete.get("snapshot_id") or "(unknown)"
            self.var_incomplete_banner.set(
                f"INCOMPLETE RESTORE DETECTED! Previous restore to '{target_id}' crashed before completing. "
                f"Recover to safety snapshot '{pre_id}' or select a snapshot below to complete recovery."
            )
            self.btn_recover_pre.configure(
                state="normal" if (incomplete.get("pre_rollback_id") and not self.read_only) else "disabled"
            )
            if not self.incomplete_frame.winfo_ismapped():
                self.incomplete_frame.pack(side="top", fill="x", padx=12, pady=(2, 4))
        else:
            if self.incomplete_frame.winfo_ismapped():
                self.incomplete_frame.pack_forget()
        all_snaps = self.backup_manager.list_snapshots()
        self._snapshots_by_id = {s.snapshot_id: s for s in all_snaps}
        total_mb = self.backup_manager.compute_total_backup_bytes() / (1024 * 1024)
        self.var_summary.set(f"{len(all_snaps)} backup(s) \u00b7 {total_mb:.2f} MB total")
        phase_ids = sorted({s.phase_id for s in all_snaps})
        filter_opts = ["All Phases"] + [f"Phase {pid}" for pid in phase_ids]
        self.combo_phase.configure(values=filter_opts)
        if self.var_filter_phase.get() not in filter_opts:
            self.var_filter_phase.set("All Phases")
        self._populate_tree()
    def _populate_tree(self) -> None:
        for item in self.tree.get_children():
            self.tree.delete(item)
        self._current_preview = None
        self.btn_rollback_resume.configure(state="disabled", text="\u25b6 Rollback & Resume")
        self.btn_restore.configure(state="disabled", text="\u21ba Rollback Only")
        self.btn_delete.configure(state="disabled", text="\U0001f5d1 Delete Backup")
        selected_filter = self.var_filter_phase.get()
        phase_filter: Optional[int] = None
        if selected_filter.startswith("Phase "):
            try:
                phase_filter = int(selected_filter.split()[1])
            except ValueError:
                phase_filter = None
        shown = 0
        for rec in self._snapshots_by_id.values():
            if phase_filter is not None and rec.phase_id != phase_filter:
                continue
            size_str = (
                f"{rec.total_bytes / (1024 * 1024):.2f} MB"
                if rec.total_bytes >= 1024 * 1024
                else f"{rec.total_bytes / 1024:.1f} KB"
            )
            self.tree.insert(
                "",
                "end",
                iid=rec.snapshot_id,
                values=(
                    f"Phase {rec.phase_id}",
                    rec.date_str or "-",
                    rec.time_str or "-",
                    rec.kind,
                    rec.file_count,
                    size_str,
                    rec.snapshot_id,
                    rec.note,
                ),
            )
            shown += 1
        if hasattr(self, "tree_enhancer"):
            self.tree_enhancer.reapply_zebra_tags()
        if shown == 0:
            self._set_preview_text(
                "No backups found yet for this workspace.\n\n"
                "Backups are created automatically at phase milestones and on the configured periodic interval, "
                "or you can click 'Take Manual Snapshot Now' above."
            )
        else:
            self._set_preview_text(
                "Select a backup above to preview a Rollback / Roll-Forward, or select one or more backups to Delete."
            )
    def _on_snapshot_selected(self, _event: object = None) -> None:
        sel = list(self.tree.selection())
        if not sel:
            self._current_preview = None
            self.btn_rollback_resume.configure(state="disabled", text="\u25b6 Rollback & Resume")
            self.btn_restore.configure(state="disabled", text="\u21ba Rollback Only")
            self.btn_delete.configure(state="disabled", text="\U0001f5d1 Delete Backup")
            return
        if len(sel) > 1:
            self._current_preview = None
            self.btn_rollback_resume.configure(state="disabled", text="\u25b6 Rollback & Resume")
            self.btn_restore.configure(state="disabled", text="\u21ba Select 1 Backup to Restore")
            self.btn_delete.configure(
                state="disabled" if self.read_only else "normal",
                text=f"\U0001f5d1 Delete Selected ({len(sel)})",
            )
            total_b = sum(self._snapshots_by_id[sid].total_bytes for sid in sel if sid in self._snapshots_by_id)
            lines = [
                f"MULTIPLE BACKUPS SELECTED FOR DELETION ({len(sel)} backups, ~{total_b / (1024 * 1024):.2f} MB payload):",
                "-" * 74,
            ]
            for sid in sel:
                rec = self._snapshots_by_id.get(sid)
                if rec:
                    lines.append(
                        f"  x Phase {rec.phase_id} | {rec.date_str} {rec.time_str} | {rec.kind} | {rec.snapshot_id}"
                    )
            lines.append("")
            lines.append("Select a single backup if you want to Rollback or Roll-Forward.")
            self._set_preview_text("\n".join(lines))
            return
        snap_id = sel[0]
        rec = self._snapshots_by_id.get(snap_id)
        self.btn_delete.configure(state="disabled" if self.read_only else "normal", text="\U0001f5d1 Delete Backup")
        try:
            preview = self.backup_manager.preview_restore(snap_id)
        except Exception as err:
            self._current_preview = None
            self.btn_rollback_resume.configure(state="disabled", text="\u25b6 Rollback & Resume")
            self.btn_restore.configure(state="disabled", text="\u21ba Rollback Only")
            self._set_preview_text(f"Error building restore preview for '{snap_id}':\n{err}")
            return
        self._current_preview = preview
        btn_label = "\u23e9 Roll-Forward Only" if preview.direction == "rollforward" else "\u23ea Rollback Only"
        self.btn_restore.configure(state="disabled" if self.read_only else "normal", text=btn_label)
        if self.read_only:
            self.btn_rollback_resume.configure(state="disabled", text="\u25b6 Rollback & Resume")
        elif rec is not None and rec.session_finished:
            self.btn_rollback_resume.configure(state="disabled", text="\u25b6 Project Finished (Not Resumable)")
        else:
            target_p = (rec.active_phase_id or rec.phase_id) if rec is not None else preview.phase_id
            verb = "Roll-Forward" if preview.direction == "rollforward" else "Rollback"
            self.btn_rollback_resume.configure(state="normal", text=f"\u25b6 {verb} & Resume (P{target_p})")
        self._render_preview(preview, rec=rec)
    def _render_preview(self, preview: RestorePreview, rec: Optional[SnapshotRecord] = None) -> None:
        action_title = "ROLL-FORWARD" if preview.direction == "rollforward" else "ROLLBACK"
        resume_status = "Unknown"
        if rec is not None:
            if rec.session_finished:
                resume_status = (
                    "COMPLETED (Project already finished in this snapshot \u2014 "
                    "select an earlier checkpoint or milestone to resume)"
                )
            else:
                target_p = rec.active_phase_id or rec.phase_id
                resume_status = f"RESUMABLE (Will resume execution on Phase {target_p})"
        lines: List[str] = [
            f"Action   : {action_title}",
            f"Backup   : {preview.snapshot_id}",
            f"Phase    : Phase {preview.phase_id}  |  Date: {preview.date_str}  |  Time: {preview.time_str}  |  Type: {preview.kind}",
            f"Session  : {resume_status}",
            f"Impact   : Overwrite={len(preview.files_to_overwrite)} | "
            f"Restore missing={len(preview.files_to_restore)} | "
            f"Extra files to remove={len(preview.files_to_delete)} | "
            f"Unchanged={preview.unchanged_count}",
            "",
            f"[NOTICE] {preview.external_side_effects_notice}",
            "-" * 74,
        ]
        if preview.files_to_overwrite:
            lines.append(f"FILES TO OVERWRITE ({len(preview.files_to_overwrite)}):")
            for p in preview.files_to_overwrite:
                lines.append(f"  ~ {p}")
            lines.append("")
        if preview.files_to_restore:
            lines.append(f"FILES TO RESTORE ({len(preview.files_to_restore)}):")
            for p in preview.files_to_restore:
                lines.append(f"  + {p}")
            lines.append("")
        if preview.files_to_delete or preview.dirs_to_delete:
            lines.append(
                f"EXTRA FILES / FOLDERS NOT IN THIS BACKUP "
                f"({len(preview.files_to_delete)} files, {len(preview.dirs_to_delete)} dirs):"
            )
            for p in preview.files_to_delete:
                lines.append(f"  - {p}")
            for d in preview.dirs_to_delete:
                lines.append(f"  - {d}/")
            lines.append("")
        if not (preview.files_to_overwrite or preview.files_to_restore or preview.files_to_delete):
            lines.append("Workspace files match this backup. Restoring will still sync phase plan & SHA-256 locks.")
        self._set_preview_text("\n".join(lines))
    def _detect_current_phase_id(self) -> int:
        plan_data = read_json_safe(self.config.plan_file)
        if isinstance(plan_data, dict) and plan_data.get("active_phase_id"):
            try:
                return int(plan_data["active_phase_id"])
            except Exception:
                pass
        return 1
    def _take_manual_snapshot(self) -> None:
        if self.read_only:
            return
        try:
            phase_id = self._detect_current_phase_id()
            rec = self.backup_manager.create_snapshot(
                phase_id=phase_id,
                kind="milestone",
                skip_if_unchanged=False,
                note="Manual checkpoint from Backup Manager",
            )
            self._refresh_snapshots()
            if rec is not None:
                messagebox.showinfo(
                    "Snapshot Created",
                    f"Saved Phase {rec.phase_id} backup ({rec.date_str} {rec.time_str}):\n"
                    f"{rec.snapshot_id} ({rec.file_count} files).",
                    parent=self,
                )
        except Exception as err:
            messagebox.showerror("Snapshot Error", str(err), parent=self)
    def _recover_to_pre_rollback(self) -> None:
        if self.read_only:
            return
        incomplete = self.backup_manager.inspect_incomplete_restore()
        if not incomplete or not incomplete.get("pre_rollback_id"):
            return
        pre_id = str(incomplete["pre_rollback_id"])
        if not messagebox.askyesno(
            "Confirm Recovery \u2014 Incomplete Restore",
            f"Are you sure you want to restore workspace and state back to safety snapshot:\n{pre_id}?",
            icon=messagebox.WARNING,
            default=messagebox.NO,
            parent=self,
        ):
            return
        self._perform_restore_call(
            snapshot_id=pre_id,
            delete_new_files=True,
            create_pre_rollback=False,
            allow_incomplete_recovery=True,
            resume_after=False,
        )
    def _execute_delete(self) -> None:
        if self.read_only:
            return
        sel = list(self.tree.selection())
        if not sel:
            return
        details_lines: List[str] = []
        total_bytes = 0
        for sid in sel:
            rec = self._snapshots_by_id.get(sid)
            if rec:
                total_bytes += rec.total_bytes
                details_lines.append(
                    f"\u2022 Phase {rec.phase_id} | {rec.date_str} {rec.time_str} ({rec.kind}) \u2014 {rec.snapshot_id}"
                )
            else:
                details_lines.append(f"\u2022 {sid}")
        shown_lines = "\n".join(details_lines[:10])
        if len(details_lines) > 10:
            shown_lines += f"\n... and {len(details_lines) - 10} more"
        size_label = (
            f"{total_bytes / (1024 * 1024):.2f} MB"
            if total_bytes >= 1024 * 1024
            else f"{total_bytes / 1024:.1f} KB"
        )
        confirm_msg = (
            f"Are you sure you want to PERMANENTLY DELETE {len(sel)} backup(s) (~{size_label})?\n\n"
            f"{shown_lines}\n\n"
            "This removes all backup files and metadata completely from disk.\n"
            "Deleted backups cannot be recovered or selected for Rollback/Roll-Forward again."
        )
        if not messagebox.askyesno(
            "Confirm Permanent Backup Deletion",
            confirm_msg,
            icon=messagebox.WARNING,
            default=messagebox.NO,
            parent=self,
        ):
            return
        deleted_count = 0
        freed_total = 0
        errors: List[str] = []
        for sid in sel:
            try:
                res = self.backup_manager.delete_snapshot(sid)
                deleted_count += 1
                freed_total += int(res.get("freed_bytes", 0))
            except Exception as err:
                errors.append(f"{sid}: {err}")
        self._refresh_snapshots()
        freed_str = (
            f"{freed_total / (1024 * 1024):.2f} MB"
            if freed_total >= 1024 * 1024
            else f"{freed_total / 1024:.1f} KB"
        )
        if errors:
            messagebox.showwarning(
                "Delete Completed with Warnings",
                f"Deleted {deleted_count} backup(s) (freed {freed_str}).\n\n"
                "Could not delete:\n" + "\n".join(errors),
                parent=self,
            )
        else:
            messagebox.showinfo(
                "Backup Deleted",
                f"Permanently deleted {deleted_count} backup(s) and freed {freed_str} of disk space.",
                parent=self,
            )
    def _execute_restore(self, resume_after: bool = False) -> None:
        if self._current_preview is None or self.read_only:
            return
        preview = self._current_preview
        delete_new = bool(self.var_delete_new.get())
        incomplete = self.backup_manager.inspect_incomplete_restore() is not None
        action_label = "Roll-Forward" if preview.direction == "rollforward" else "Rollback"
        del_line = (
            f"- Delete {len(preview.files_to_delete)} extra file(s) not in this backup\n"
            if delete_new
            else "- Keep extra files untouched\n"
        )
        resume_line = "\nAfter restore completes, LAPO will immediately resume execution from this checkpoint.\n" if resume_after else "\n"
        confirm_msg = (
            f"Are you sure you want to {action_label} to:\n"
            f"Phase {preview.phase_id} | {preview.date_str} {preview.time_str} ({preview.kind})\n"
            f"ID: {preview.snapshot_id}\n\n"
            f"- Overwrite {len(preview.files_to_overwrite)} modified file(s)\n"
            f"- Restore {len(preview.files_to_restore)} missing file(s)\n"
            f"{del_line}"
            "- Sync phase_execution_plan.json, locks.json, state.json & journal.json\n"
            f"{resume_line}"
            "An automatic `pre_rollback` safety snapshot of your current workspace will be saved first.\n"
            f"{preview.external_side_effects_notice}"
        )
        if not messagebox.askyesno(
            f"Confirm Phase {action_label}",
            confirm_msg,
            icon=messagebox.WARNING,
            default=messagebox.NO,
            parent=self,
        ):
            return
        self._perform_restore_call(
            snapshot_id=preview.snapshot_id,
            delete_new_files=delete_new,
            create_pre_rollback=True,
            allow_incomplete_recovery=incomplete,
            resume_after=resume_after,
        )
    def _perform_restore_call(
        self,
        *,
        snapshot_id: str,
        delete_new_files: bool,
        create_pre_rollback: bool,
        allow_incomplete_recovery: bool,
        resume_after: bool = False,
    ) -> None:
        try:
            outcome = self.backup_manager.restore_snapshot(
                snapshot_id,
                delete_new_files=delete_new_files,
                create_pre_rollback=create_pre_rollback,
                allow_incomplete_recovery=allow_incomplete_recovery,
            )
        except Exception as err:
            messagebox.showerror("Restore Failed", str(err), parent=self)
            self._refresh_snapshots()
            return
        self.outcome = outcome
        if self._on_restored is not None:
            self._on_restored(outcome)
        if resume_after:
            self.resume_requested = True
            self.destroy()
            return
        self._refresh_snapshots()
        action_label = "Roll-Forward" if outcome.direction == "rollforward" else "Rollback"
        messagebox.showinfo(
            f"{action_label} Completed",
            f"{action_label} to '{outcome.snapshot_id}' completed successfully!\n\n"
            f"Overwritten: {outcome.overwritten_count}\n"
            f"Restored missing: {outcome.restored_count}\n"
            f"Removed extra files: {outcome.deleted_count}\n"
            f"SHA-256 verified files: {outcome.verified_hashes}\n"
            f"State files synced: {', '.join(outcome.state_files_restored) or 'none'}\n"
            f"Safety pre_rollback: {outcome.pre_rollback_id or 'none'}",
            parent=self,
        )