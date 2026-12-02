"""
Per-command User Approval Dialog for LAPO `approved_full_access` terminal profile.
Displays exact shell, working directory, timeout, full command text, and heuristic
risk warnings (LOW / MEDIUM / HIGH) with a fail-closed default (Deny) and an optional
per-phase LOW-risk auto-approve shortcut.
"""
from __future__ import annotations
import tkinter as tk
from tkinter import ttk
from typing import Tuple
from lapo.core.terminal_runner import AUTO_APPROVE_LOW_RISK_NOTE_TOKEN, TerminalApprovalRequest
from lapo.ui.theme_manager import ThemeManager
from lapo.ui.window_focus import center_window_safely, focus_modal_window, restore_root_for_modal

class TerminalApprovalDialog(tk.Toplevel):
    """Modal fail-closed approval prompt for Full Access shell commands."""
    def __init__(
        self,
        parent: tk.Misc,
        theme_manager: ThemeManager,
        request: TerminalApprovalRequest,
    ) -> None:
        super().__init__(parent)
        self.theme = theme_manager
        self.request = request
        self.result: Tuple[bool, str] = (False, "Denied by user (dialog closed)")
        self.var_reason = tk.StringVar(value="")
        self.title(f"LAPO \u2014 Approve Terminal Command [{request.risk_level} RISK]")
        root = restore_root_for_modal(parent) or parent.winfo_toplevel()
        self.theme.style_toplevel(self)
        self.transient(root)
        self.after_idle(lambda: (center_window_safely(self, parent), focus_modal_window(self)))
        width, height = 760, 480
        self.minsize(640, 400)
        self._center_on_parent(parent, width, height)
        self._build_ui()
        self.bind("<Escape>", lambda _e: self._on_deny())
        self.protocol("WM_DELETE_WINDOW", self._on_deny)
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
            x, y = 100, 80
        self.geometry(f"{width}x{height}+{x}+{y}")
    def _build_ui(self) -> None:
        req = self.request
        footer = ttk.Frame(self, padding=(12, 8, 12, 10))
        footer.pack(side="bottom", fill="x")
        ttk.Separator(self, orient="horizontal").pack(side="bottom", fill="x")
        ttk.Label(footer, text="Optional note (sent back if denied):", style="BgMuted.TLabel").pack(
            side="left", padx=(0, 6)
        )
        ttk.Entry(footer, textvariable=self.var_reason, width=22).pack(side="left", fill="x", expand=True, padx=(0, 10))
        approve_style = "Danger.TButton" if req.risk_level == "HIGH" else "Success.TButton"
        self.btn_approve = ttk.Button(
            footer,
            text="\u2714 Approve & Execute",
            style=approve_style,
            command=self._on_approve,
        )
        self.btn_approve.pack(side="right")
        if req.risk_level == "LOW":
            self.btn_approve_low_phase = ttk.Button(
                footer,
                text="\u26a1 Approve + Auto LOW (Phase)",
                style="Accent.TButton",
                command=self._on_approve_low_phase,
            )
            self.btn_approve_low_phase.pack(side="right", padx=(0, 8))
        self.btn_deny = ttk.Button(
            footer,
            text="\u2716 Deny",
            style="Warning.TButton",
            command=self._on_deny,
        )
        self.btn_deny.pack(side="right", padx=(0, 8))
        header = ttk.Frame(self, padding=(12, 10, 12, 4))
        header.pack(side="top", fill="x")
        ttk.Label(header, text="Terminal Command Approval Required", style="Title.TLabel").pack(side="left")
        if req.risk_level == "HIGH":
            badge_style = "DangerBadge.TLabel"
        elif req.risk_level == "MEDIUM":
            badge_style = "WarnBadge.TLabel"
        else:
            badge_style = "Badge.TLabel"
        ttk.Label(header, text=f"RISK: {req.risk_level}", style=badge_style).pack(side="right")
        meta_frame = ttk.LabelFrame(self, text=" Execution Context ", padding=8)
        meta_frame.pack(fill="x", padx=12, pady=(4, 6))
        row_meta = ttk.Frame(meta_frame, style="Panel.TFrame")
        row_meta.pack(fill="x")
        ttk.Label(row_meta, text=f"Phase: {req.phase_id}").pack(side="left", padx=(0, 16))
        ttk.Label(row_meta, text=f"Shell: {req.shell}").pack(side="left", padx=(0, 16))
        ttk.Label(row_meta, text=f"Timeout: {req.timeout_s}s").pack(side="left", padx=(0, 16))
        ttk.Label(row_meta, text=f"Profile: {req.profile}", style="Muted.TLabel").pack(side="right")
        ttk.Label(meta_frame, text=f"Working Dir: {req.cwd}", style="Muted.TLabel").pack(anchor="w", pady=(4, 0))
        cmd_frame = ttk.LabelFrame(self, text=" Exact Command to Execute ", padding=6)
        cmd_frame.pack(fill="both", expand=True, padx=12, pady=(0, 6))
        txt_cmd = tk.Text(cmd_frame, height=6, wrap="word", font=("Consolas", 10))
        self.theme.style_text_widget(txt_cmd)
        txt_cmd.insert("1.0", req.command)
        txt_cmd.configure(state="disabled")
        vsb = ttk.Scrollbar(cmd_frame, orient="vertical", command=txt_cmd.yview)
        txt_cmd.configure(yscrollcommand=vsb.set)
        txt_cmd.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        warn_frame = ttk.LabelFrame(self, text=" Security & Risk Assessment ", padding=8)
        warn_frame.pack(fill="x", padx=12, pady=(0, 6))
        if req.risk_reasons:
            reasons_text = "\n".join(f"\u2022 {r}" for r in req.risk_reasons)
            lbl_style = "Danger.TLabel" if req.risk_level == "HIGH" else "Warning.TLabel"
            ttk.Label(
                warn_frame,
                text=reasons_text,
                style=lbl_style,
                wraplength=700,
                justify="left",
            ).pack(anchor="w", pady=(0, 4))
        else:
            ttk.Label(
                warn_frame,
                text="No high-risk shell patterns detected by heuristic scanner.",
                style="Muted.TLabel",
            ).pack(anchor="w", pady=(0, 4))
        ttk.Label(
            warn_frame,
            text=(
                "Reminder: Full Access executes with your OS user privileges (not an OS sandbox). "
                "Inspect the command carefully before approving."
            ),
            style="Muted.TLabel",
            wraplength=700,
            justify="left",
        ).pack(anchor="w")
        self.btn_deny.focus_set()
    def _on_approve(self) -> None:
        note = self.var_reason.get().strip() or "Approved via GUI"
        self.result = (True, note)
        self.destroy()
    def _on_approve_low_phase(self) -> None:
        base_note = self.var_reason.get().strip() or "Approved via GUI"
        self.result = (True, f"{base_note} {AUTO_APPROVE_LOW_RISK_NOTE_TOKEN}")
        self.destroy()
    def _on_deny(self) -> None:
        note = self.var_reason.get().strip() or "Denied by user via GUI"
        self.result = (False, note)
        self.destroy()