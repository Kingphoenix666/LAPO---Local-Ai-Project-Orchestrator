"""
Cross-platform modal focus & minimized-root restoration helpers for Tkinter on Windows/Linux/macOS.
Uses explicit 64-bit Win32 ctypes signatures (`wintypes.HWND`, `wintypes.DWORD`) so
`ShowWindow(SW_RESTORE)`, off-screen `-32000` rect rescue, `AttachThreadInput`, and
`SetWindowPos(HWND_TOPMOST -> HWND_NOTOPMOST)` work reliably on 64-bit Windows 11.
"""
from __future__ import annotations
import ctypes
import sys
from typing import Any, Callable, Optional, Tuple
_SW_RESTORE = 9
_SW_SHOW = 5
_GA_ROOT = 2
_SWP_NOSIZE = 0x0001
_SWP_NOMOVE = 0x0002
_SWP_NOZORDER = 0x0004
_SWP_SHOWWINDOW = 0x0040
_WIN32_APIS: Optional[Tuple[Any, Any, Any]] = None
def _get_win32_apis() -> Tuple[Any, Any, Any]:
    """Lazily initialize isolated WinDLL handles with strict 64-bit argtypes/restype."""
    global _WIN32_APIS
    if _WIN32_APIS is not None:
        return _WIN32_APIS
    from ctypes import wintypes
    class _RECT(ctypes.Structure):
        _fields_ = [
            ("left", wintypes.LONG),
            ("top", wintypes.LONG),
            ("right", wintypes.LONG),
            ("bottom", wintypes.LONG),
        ]
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetParent.argtypes = [wintypes.HWND]
    user32.GetParent.restype = wintypes.HWND
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsIconic.restype = wintypes.BOOL
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wintypes.BOOL
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(_RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL
    user32.GetForegroundWindow.argtypes = []
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    kernel32.GetCurrentThreadId.argtypes = []
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD
    user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    user32.AttachThreadInput.restype = wintypes.BOOL
    user32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    user32.SetWindowPos.restype = wintypes.BOOL
    user32.BringWindowToTop.argtypes = [wintypes.HWND]
    user32.BringWindowToTop.restype = wintypes.BOOL
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.SetActiveWindow.argtypes = [wintypes.HWND]
    user32.SetActiveWindow.restype = wintypes.HWND
    _WIN32_APIS = (user32, kernel32, _RECT)
    return _WIN32_APIS
def _win32_top_hwnd(widget: Any) -> int:
    """Resolve the true 64-bit Win32 top-level frame HWND for a Tk window."""
    if sys.platform != "win32":
        return 0
    try:
        from ctypes import wintypes
        raw_id = int(widget.winfo_id())
        if raw_id <= 0:
            return 0
        user32, _, _ = _get_win32_apis()
        ancestor = user32.GetAncestor(wintypes.HWND(raw_id), _GA_ROOT)
        if ancestor:
            return int(ancestor)
        parent = user32.GetParent(wintypes.HWND(raw_id))
        return int(parent) if parent else raw_id
    except Exception:
        return 0
def _win32_force_foreground(hwnd: int) -> None:
    """Restore (if iconic), rescue off-screen -32000 coordinates, and bring window to foreground."""
    if sys.platform != "win32" or hwnd <= 0:
        return
    try:
        from ctypes import wintypes
        user32, kernel32, rect_cls = _get_win32_apis()
        h = wintypes.HWND(hwnd)
        if user32.IsIconic(h):
            user32.ShowWindow(h, _SW_RESTORE)
        else:
            user32.ShowWindow(h, _SW_SHOW)
        rect = rect_cls()
        if user32.GetWindowRect(h, ctypes.byref(rect)):
            if rect.left < -1000 or rect.top < -1000:
                user32.SetWindowPos(
                    h,
                    None,
                    100,
                    100,
                    0,
                    0,
                    _SWP_NOSIZE | _SWP_NOZORDER | _SWP_SHOWWINDOW,
                )
        fg_hwnd = user32.GetForegroundWindow()
        pid_out = wintypes.DWORD(0)
        fg_tid = int(user32.GetWindowThreadProcessId(fg_hwnd, ctypes.byref(pid_out))) if fg_hwnd else 0
        cur_tid = int(kernel32.GetCurrentThreadId())
        attached = False
        if fg_tid > 0 and fg_tid != cur_tid:
            attached = bool(user32.AttachThreadInput(fg_tid, cur_tid, True))
        try:
            flags = _SWP_NOMOVE | _SWP_NOSIZE | _SWP_SHOWWINDOW
            user32.SetWindowPos(h, wintypes.HWND(-1), 0, 0, 0, 0, flags)  # HWND_TOPMOST
            user32.SetWindowPos(h, wintypes.HWND(-2), 0, 0, 0, 0, flags)  # HWND_NOTOPMOST
            user32.BringWindowToTop(h)
            user32.SetForegroundWindow(h)
            user32.SetActiveWindow(h)
        finally:
            if attached:
                user32.AttachThreadInput(fg_tid, cur_tid, False)
    except Exception:
        pass
def _clear_topmost_safe(win: Any) -> None:
    try:
        if hasattr(win, "winfo_exists") and not win.winfo_exists():
            return
        win.attributes("-topmost", False)
    except Exception:
        pass
def _delayed_win32_nudge(win: Any, restore_cb: Callable[[int], None]) -> None:
    try:
        if hasattr(win, "winfo_exists") and not win.winfo_exists():
            return
        hwnd = _win32_top_hwnd(win)
        if hwnd > 0:
            restore_cb(hwnd)
        win.lift()
    except Exception:
        pass
def restore_root_for_modal(
    parent: Any,
    win32_restore_fn: Optional[Callable[[int], None]] = None,
) -> Any:
    """Force-restore a minimized/hidden root window and bring it above other apps before opening a modal."""
    try:
        root = parent.winfo_toplevel() if hasattr(parent, "winfo_toplevel") else parent
    except Exception:
        root = parent
    if root is None:
        return None
    try:
        if hasattr(root, "winfo_exists") and not root.winfo_exists():
            return root
    except Exception:
        pass
    try:
        cur_state = str(root.state()).lower()
    except Exception:
        cur_state = ""
    if cur_state in ("iconic", "withdrawn"):
        try:
            root.deiconify()
        except Exception:
            pass
    restore_cb = win32_restore_fn or _win32_force_foreground
    hwnd = _win32_top_hwnd(root)
    if hwnd > 0 or win32_restore_fn is not None:
        try:
            restore_cb(hwnd)
        except Exception:
            pass
    try:
        root.update_idletasks()
    except Exception:
        pass
    try:
        if str(root.state()).lower() == "iconic":
            root.state("normal")
            root.update_idletasks()
    except Exception:
        pass
    try:
        root.lift()
    except Exception:
        pass
    try:
        root.attributes("-topmost", True)
        if hasattr(root, "after"):
            root.after(250, lambda: _clear_topmost_safe(root))
        else:
            root.attributes("-topmost", False)
    except Exception:
        pass
    return root
def compute_centered_geometry(
    parent_x: int,
    parent_y: int,
    parent_w: int,
    parent_h: int,
    dlg_w: int,
    dlg_h: int,
    screen_w: int,
    screen_h: int,
    margin: int = 20,
) -> Tuple[int, int]:
    """Compute guaranteed on-screen (x, y) coordinates even if parent reported minimized/off-screen rect."""
    sw = max(320, int(screen_w))
    sh = max(240, int(screen_h))
    dw = max(100, int(dlg_w))
    dh = max(100, int(dlg_h))
    parent_valid = (
        parent_w >= 80
        and parent_h >= 80
        and -1000 < parent_x < sw - 20
        and -1000 < parent_y < sh - 20
    )
    if parent_valid:
        raw_x = parent_x + (parent_w - dw) // 2
        raw_y = parent_y + (parent_h - dh) // 2
    else:
        raw_x = (sw - dw) // 2
        raw_y = (sh - dh) // 2
    max_x = max(margin, sw - dw - margin)
    max_y = max(margin, sh - dh - 60)
    x = max(margin, min(raw_x, max_x))
    y = max(margin, min(raw_y, max_y))
    return int(x), int(y)
def center_window_safely(
    dialog: Any,
    parent: Any,
    width: Optional[int] = None,
    height: Optional[int] = None,
) -> Tuple[int, int]:
    """Center a dialog over its parent (or screen fallback) and clamp strictly inside the visible monitor."""
    try:
        dialog.update_idletasks()
    except Exception:
        pass
    try:
        root = parent.winfo_toplevel() if hasattr(parent, "winfo_toplevel") else parent
        root.update_idletasks()
        px = int(root.winfo_rootx())
        py = int(root.winfo_rooty())
        pw = int(root.winfo_width())
        ph = int(root.winfo_height())
    except Exception:
        px, py, pw, ph = -32000, -32000, 0, 0
    try:
        dw = int(width or dialog.winfo_width() or dialog.winfo_reqwidth() or 620)
        dh = int(height or dialog.winfo_height() or dialog.winfo_reqheight() or 440)
        sw = int(dialog.winfo_screenwidth() or 1280)
        sh = int(dialog.winfo_screenheight() or 800)
    except Exception:
        dw, dh, sw, sh = int(width or 620), int(height or 440), 1280, 800
    x, y = compute_centered_geometry(px, py, pw, ph, dw, dh, sw, sh)
    try:
        if width and height:
            dialog.geometry(f"{dw}x{dh}+{x}+{y}")
        else:
            dialog.geometry(f"+{x}+{y}")
    except Exception:
        pass
    return x, y
def _forward_root_focus_to_modal(root: Any, dialog: Any) -> None:
    try:
        if not dialog.winfo_exists():
            return
        dialog.lift()
        dialog.focus_force()
    except Exception:
        pass
def focus_modal_window(
    dialog: Any,
    win32_restore_fn: Optional[Callable[[int], None]] = None,
) -> None:
    """Ensure a modal Toplevel is visible, lifted above other apps, focused, and grabs input safely."""
    try:
        dialog.deiconify()
    except Exception:
        pass
    try:
        dialog.update_idletasks()
    except Exception:
        pass
    try:
        dialog.lift()
    except Exception:
        pass
    try:
        dialog.attributes("-topmost", True)
        if hasattr(dialog, "after"):
            dialog.after(350, lambda: _clear_topmost_safe(dialog))
        else:
            dialog.attributes("-topmost", False)
    except Exception:
        pass
    restore_cb = win32_restore_fn or _win32_force_foreground
    hwnd = _win32_top_hwnd(dialog)
    if hwnd > 0 or win32_restore_fn is not None:
        try:
            restore_cb(hwnd)
        except Exception:
            pass
    if win32_restore_fn is None and hasattr(dialog, "after"):
        try:
            dialog.after(80, lambda: _delayed_win32_nudge(dialog, restore_cb))
        except Exception:
            pass
    try:
        master = getattr(dialog, "master", None)
        if master is not None and hasattr(master, "bind") and hasattr(dialog, "bind"):
            bind_id = master.bind("<FocusIn>", lambda _e: _forward_root_focus_to_modal(master, dialog), add="+")
            if bind_id:
                dialog.bind(
                    "<Destroy>",
                    lambda _e: _unbind_safe(master, "<FocusIn>", bind_id),
                    add="+",
                )
    except Exception:
        pass
    try:
        dialog.focus_force()
    except Exception:
        try:
            dialog.focus_set()
        except Exception:
            pass
    try:
        dialog.grab_set()
    except Exception:
        pass
def _unbind_safe(widget: Any, sequence: str, funcid: str) -> None:
    try:
        if hasattr(widget, "winfo_exists") and widget.winfo_exists():
            widget.unbind(sequence, funcid)
    except Exception:
        pass