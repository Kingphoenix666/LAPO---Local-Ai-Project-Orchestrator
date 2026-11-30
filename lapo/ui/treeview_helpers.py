"""
Shared ttk.Treeview ergonomics for LAPO:
- Empty-space click deselection
- Horizontal scrollbar + content-aware last-column sizing (activates h-scroll on long rows)
- Theme-aware Zebra Striping (odd/even row shading)
- Excel-like double-click column separator Auto-Fit
- Smart multi-type column header sorting with directional arrows
"""
from __future__ import annotations
import re
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk
from typing import Any, Callable, Dict, Optional, Tuple
_SIZE_RE = re.compile(r"^([0-9]+(?:\.[0-9]+)?)\s*(B|KB|MB|GB)$", re.IGNORECASE)
_PHASE_RE = re.compile(r"^Phase\s+(\d+)$", re.IGNORECASE)
_NUM_RE = re.compile(r"^-?\d+(?:\.\d+)?$")
_ARROW_UP = "\u25b2"
_ARROW_DOWN = "\u25bc"
def default_smart_sort_key(raw_value: Any) -> Tuple[int, Any]:
    """Sort key supporting Phase numbers, file sizes, numbers, ISO dates/times, and text."""
    text = str(raw_value or "").strip()
    if not text or text == "-":
        return (3, "")
    m_phase = _PHASE_RE.match(text)
    if m_phase:
        return (0, int(m_phase.group(1)))
    m_size = _SIZE_RE.match(text)
    if m_size:
        num = float(m_size.group(1))
        unit = m_size.group(2).upper()
        mult = {"B": 1.0, "KB": 1024.0, "MB": 1024.0 ** 2, "GB": 1024.0 ** 3}[unit]
        return (0, num * mult)
    if _NUM_RE.match(text):
        return (0, float(text))
    return (1, text.lower())
class TreeviewEnhancer:
    """Attaches horizontal scroll, zebra striping, deselect, Excel auto-fit, and sorting to a Treeview."""
    def __init__(
        self,
        tree: ttk.Treeview,
        *,
        theme_manager: Any = None,
        column_titles: Optional[Dict[str, str]] = None,
        sort_key_fns: Optional[Dict[str, Callable[[str], Any]]] = None,
        min_col_width: int = 48,
        max_col_width: int = 2400,
    ) -> None:
        self.tree = tree
        self.theme = theme_manager
        self._sort_key_fns = sort_key_fns or {}
        self._min_col_width = min_col_width
        self._max_col_width = max_col_width
        self._last_viewport_w: int = -1
        cols = list(tree["columns"])
        self._base_titles: Dict[str, str] = {}
        self._initial_widths: Dict[str, int] = {}
        for col in cols:
            if column_titles and col in column_titles:
                self._base_titles[col] = column_titles[col]
            else:
                existing = str(tree.heading(col, "text") or col)
                self._base_titles[col] = existing.rstrip(f" {_ARROW_UP}{_ARROW_DOWN}")
            try:
                self._initial_widths[col] = max(min_col_width, int(tree.column(col, "width")))
            except Exception:
                self._initial_widths[col] = 120
        # Disable auto-stretch on the last column so ttk.Treeview never compresses it below
        # its longest row text; horizontal scrolling activates automatically on overflow.
        if cols:
            self.tree.column(cols[-1], stretch=False)
        self._sort_col: Optional[str] = None
        self._sort_ascending: bool = True
        self._bind_events()
        self.apply_theme_colors()
        if self.theme is not None and hasattr(self.theme, "register_treeview"):
            self.theme.register_treeview(self)
        try:
            self.tree.after_idle(self.sync_last_column_width)
        except Exception:
            pass
    def _bind_events(self) -> None:
        self.tree.bind("<Button-1>", self._on_click, add="+")
        self.tree.bind("<Double-1>", self._on_double_click, add="+")
        self.tree.bind("<Configure>", self._on_configure, add="+")
    def _on_configure(self, event: tk.Event) -> None:
        vw = int(getattr(event, "width", 0) or 0)
        if vw > 1 and vw != self._last_viewport_w:
            self._last_viewport_w = vw
            self.sync_last_column_width()
    def _measure_column_content_width(self, col_name: str, *, include_initial_floor: bool = False) -> int:
        cols = list(self.tree["columns"])
        if col_name not in cols:
            return self._min_col_width
        col_idx = cols.index(col_name)
        try:
            body_font = tkfont.Font(family="Segoe UI", size=9)
        except Exception:
            body_font = tkfont.nametofont("TkDefaultFont")
        head_font = tkfont.Font(family="Segoe UI", size=9, weight="bold")
        title = self._base_titles.get(col_name, col_name)
        best_px = head_font.measure(f"{title} {_ARROW_UP}") + 28
        if include_initial_floor:
            best_px = max(best_px, self._initial_widths.get(col_name, self._min_col_width))
        for iid in self.tree.get_children(""):
            vals = self.tree.item(iid, "values")
            if col_idx < len(vals):
                cell_txt = str(vals[col_idx] or "")
                if cell_txt:
                    w = body_font.measure(cell_txt) + 32
                    if w > best_px:
                        best_px = w
        return max(self._min_col_width, min(self._max_col_width, best_px))
    def sync_last_column_width(self) -> int:
        """
        Ensures the rightmost column is always wide enough for its longest cell text
        (activating horizontal scroll if it overflows the viewport) while expanding cleanly
        to fill leftover viewport width when the window is wider than the content.
        """
        cols = list(self.tree["columns"])
        if not cols:
            return 0
        last_col = cols[-1]
        content_w = self._measure_column_content_width(last_col, include_initial_floor=True)
        other_w = 0
        for c in cols[:-1]:
            try:
                other_w += int(self.tree.column(c, "width"))
            except Exception:
                pass
        try:
            viewport_w = int(self.tree.winfo_width())
        except Exception:
            viewport_w = 0
        remaining_w = max(0, viewport_w - other_w - 4) if viewport_w > 1 else 0
        target_w = max(content_w, remaining_w)
        try:
            cur_w = int(self.tree.column(last_col, "width"))
            cur_stretch = bool(self.tree.column(last_col, "stretch"))
        except Exception:
            cur_w, cur_stretch = -1, True
        if cur_stretch or abs(target_w - cur_w) > 1:
            self.tree.column(last_col, width=target_w, stretch=False)
        return target_w
    def apply_theme_colors(self) -> None:
        if self.theme is not None and hasattr(self.theme, "current"):
            palette = self.theme.current
            even_bg = palette.get("row_even", palette.get("text_bg", "#0b1016"))
            odd_bg = palette.get("row_odd", palette.get("panel_bg", "#141d26"))
            fg = palette.get("text_fg", "#d2deea")
        else:
            even_bg, odd_bg, fg = "#0b1016", "#131c26", "#d2deea"
        self.tree.tag_configure("evenrow", background=even_bg, foreground=fg)
        self.tree.tag_configure("oddrow", background=odd_bg, foreground=fg)
        self.reapply_zebra_tags()
    def reapply_zebra_tags(self) -> None:
        for idx, iid in enumerate(self.tree.get_children("")):
            existing = [t for t in self.tree.item(iid, "tags") if t not in ("evenrow", "oddrow")]
            row_tag = "evenrow" if idx % 2 == 0 else "oddrow"
            existing.append(row_tag)
            self.tree.item(iid, tags=tuple(existing))
        self.sync_last_column_width()
    def _resolve_col_name(self, col_id: str) -> Optional[str]:
        if not col_id or not col_id.startswith("#"):
            return None
        try:
            idx = int(col_id[1:]) - 1
        except ValueError:
            return None
        cols = list(self.tree["columns"])
        if 0 <= idx < len(cols):
            return cols[idx]
        return None
    def _on_click(self, event: tk.Event) -> None:
        region = self.tree.identify_region(event.x, event.y)
        if region == "heading":
            col_name = self._resolve_col_name(self.tree.identify_column(event.x))
            if col_name:
                self.sort_by_column(col_name)
            return
        if region == "separator":
            return
        if not self.tree.identify_row(event.y):
            sel = self.tree.selection()
            if sel:
                self.tree.selection_remove(*sel)
    def _on_double_click(self, event: tk.Event) -> Optional[str]:
        region = self.tree.identify_region(event.x, event.y)
        if region == "separator":
            col_name = self._resolve_col_name(self.tree.identify_column(event.x))
            if col_name:
                self.autofit_column(col_name)
            return "break"
        return None
    def autofit_column(self, col_name: str) -> int:
        cols = list(self.tree["columns"])
        if col_name not in cols:
            return 0
        final_w = self._measure_column_content_width(col_name, include_initial_floor=False)
        self.tree.column(col_name, width=final_w, stretch=False)
        if col_name != cols[-1]:
            self.sync_last_column_width()
        return final_w
    def autofit_all_columns(self) -> None:
        for col in self.tree["columns"]:
            self.autofit_column(col)
    def sort_by_column(self, col_name: str, ascending: Optional[bool] = None) -> None:
        cols = list(self.tree["columns"])
        if col_name not in cols:
            return
        col_idx = cols.index(col_name)
        if ascending is not None:
            self._sort_ascending = bool(ascending)
        elif self._sort_col == col_name:
            self._sort_ascending = not self._sort_ascending
        else:
            self._sort_ascending = True
        self._sort_col = col_name
        key_fn = self._sort_key_fns.get(col_name, default_smart_sort_key)
        items = list(self.tree.get_children(""))
        def _row_key(iid: str) -> Any:
            vals = self.tree.item(iid, "values")
            raw = vals[col_idx] if col_idx < len(vals) else ""
            return key_fn(str(raw or ""))
        items.sort(key=_row_key, reverse=not self._sort_ascending)
        for new_idx, iid in enumerate(items):
            self.tree.move(iid, "", new_idx)
        arrow = f" {_ARROW_UP}" if self._sort_ascending else f" {_ARROW_DOWN}"
        for c in cols:
            base = self._base_titles.get(c, c)
            self.tree.heading(c, text=(base + arrow) if c == col_name else base)
        self.reapply_zebra_tags()
def attach_tree_scrollbars(
    container: tk.Widget,
    tree: ttk.Treeview,
) -> Tuple[ttk.Scrollbar, ttk.Scrollbar]:
    """Packs horizontal + vertical scrollbars around `tree` inside `container` without clipping."""
    hsb = ttk.Scrollbar(container, orient="horizontal", command=tree.xview)
    vsb = ttk.Scrollbar(container, orient="vertical", command=tree.yview)
    tree.configure(xscrollcommand=hsb.set, yscrollcommand=vsb.set)
    hsb.pack(side="bottom", fill="x")
    vsb.pack(side="right", fill="y")
    tree.pack(side="left", fill="both", expand=True)
    return vsb, hsb