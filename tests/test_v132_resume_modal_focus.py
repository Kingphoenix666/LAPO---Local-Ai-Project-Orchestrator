"""Focused regression tests for LAPO v1.3.2 Fix #4: Resume Modal Focus."""
from __future__ import annotations
import ast
import unittest
from pathlib import Path
class TestV132ResumeModalFocus(unittest.TestCase):
    def test_resume_picker_uses_shared_modal_helpers_without_duplicate_grab_set(self) -> None:
        src = Path("lapo/ui/session_controller.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        fn = next(
            (n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_prompt_resume_source"),
            None,
        )
        self.assertIsNotNone(fn)
        fn_src = ast.get_source_segment(src, fn) or ""
        self.assertIn("center_window_safely(dlg, win.root", fn_src)
        self.assertIn("focus_modal_window(dlg)", fn_src)
        self.assertNotIn("dlg.grab_set()", fn_src)
        self.assertIn('root_state in ("iconic", "withdrawn")', fn_src)
if __name__ == "__main__":
    unittest.main()