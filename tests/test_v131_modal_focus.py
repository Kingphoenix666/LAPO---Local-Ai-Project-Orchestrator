"""Regression tests for Stage 0: Force-restoring minimized root window before opening modals."""
from __future__ import annotations
import unittest
from lapo.ui.window_focus import (
    compute_centered_geometry,
    focus_modal_window,
    restore_root_for_modal,
)
class _FakeWindow:
    def __init__(self, initial_state: str = "iconic") -> None:
        self._state = initial_state
        self.calls: list[tuple] = []
        self._after_callbacks: list = []
    def winfo_toplevel(self):
        return self
    def winfo_exists(self) -> bool:
        return True
    def winfo_id(self) -> int:
        return 0
    def state(self, new_state: str | None = None) -> str:
        if new_state is not None:
            self._state = new_state
            self.calls.append(("state", new_state))
        return self._state
    def deiconify(self) -> None:
        self._state = "normal"
        self.calls.append(("deiconify",))
    def lift(self) -> None:
        self.calls.append(("lift",))
    def attributes(self, name: str, val: object) -> None:
        self.calls.append(("attributes", name, val))
    def after(self, ms: int, fn) -> None:
        self.calls.append(("after", ms))
        self._after_callbacks.append(fn)
    def update_idletasks(self) -> None:
        self.calls.append(("update_idletasks",))
    def update(self) -> None:
        self.calls.append(("update",))
    def focus_force(self) -> None:
        self.calls.append(("focus_force",))
    def grab_set(self) -> None:
        self.calls.append(("grab_set",))
class TestStage0ModalWindowFocus(unittest.TestCase):
    def test_restore_minimized_root_calls_deiconify_win32_lift_and_topmost(self) -> None:
        root = _FakeWindow(initial_state="iconic")
        win32_calls: list[int] = []
        restore_root_for_modal(root, win32_restore_fn=lambda h: win32_calls.append(h))
        self.assertEqual(root.state(), "normal")
        self.assertIn(("deiconify",), root.calls)
        self.assertIn(("lift",), root.calls)
        self.assertIn(("attributes", "-topmost", True), root.calls)
        self.assertEqual(len(win32_calls), 1)
        # Executing the scheduled callback clears -topmost
        self.assertEqual(len(root._after_callbacks), 1)
        root._after_callbacks[0]()
        self.assertIn(("attributes", "-topmost", False), root.calls)
    def test_focus_modal_window_lifts_focuses_and_grabs(self) -> None:
        dlg = _FakeWindow(initial_state="normal")
        focus_modal_window(dlg, win32_restore_fn=lambda _h: None)
        self.assertIn(("deiconify",), dlg.calls)
        self.assertIn(("lift",), dlg.calls)
        self.assertIn(("focus_force",), dlg.calls)
        self.assertIn(("grab_set",), dlg.calls)
    def test_centered_geometry_recovers_from_windows_minimized_minus_32000_rect(self) -> None:
        x, y = compute_centered_geometry(
            parent_x=-32000,
            parent_y=-32000,
            parent_w=160,
            parent_h=28,
            dlg_w=760,
            dlg_h=560,
            screen_w=1920,
            screen_h=1080,
        )
        self.assertEqual(x, (1920 - 760) // 2)
        self.assertEqual(y, (1080 - 560) // 2)
    def test_centered_geometry_clamps_on_normal_parent(self) -> None:
        x, y = compute_centered_geometry(
            parent_x=100,
            parent_y=50,
            parent_w=1200,
            parent_h=800,
            dlg_w=600,
            dlg_h=400,
            screen_w=1920,
            screen_h=1080,
        )
        self.assertEqual(x, 400)
        self.assertEqual(y, 250)
if __name__ == "__main__":
    unittest.main()