"""Regression tests for LAPO v1.4.3 improvements."""
from __future__ import annotations
import json
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from lapo.config import RuntimeConfig, UserSettings
from lapo.core.orchestrator import ProjectOrchestrator
from lapo.core.orchestrator_guards import sanitize_assistant_message_with_metrics
from lapo.events import EventBus
from lapo.tools.workspace_tools import WorkspaceTools
from lapo.ui.settings_dialog import SettingsDialog
from lapo.ui.window_config_helpers import (
    apply_config_dict_to_state,
    build_runtime_config,
    default_project_settings_state,
)
class _FakeLockManager:
    def check_write_permission(self, rel_posix: str, is_existing: bool, is_placeholder: bool):
        return True, ""
    def check_delete_permission(self, rel_posix: str):
        return True, ""
    def mark_modified(self, rel_posix: str) -> None:
        pass
    def record_read(self, rel_posix: str) -> None:
        pass
    def list_locks_dicts(self):
        return []
class _FakeVerificationManager:
    def compute_worktree_fingerprint(self) -> str:
        return "fp_v143"
class _FakeVar:
    def __init__(self, value: str = '') -> None:
        self._v = value
    def get(self) -> str:
        return self._v
    def set(self, value: str) -> None:
        self._v = str(value)
class _FakeWindow:
    def __init__(self, ws: Path) -> None:
        self._ws = ws
        self.var_api_url = _FakeVar('http://127.0.0.1:47831/v1')
        self.var_workspace = _FakeVar(str(ws))
        self.var_skills = _FakeVar('')
        self.var_api_key = _FakeVar('strata-local')
        self.var_model_display = _FakeVar('demo-model')
        self._discovered_models = {}
        self._settings_state = default_project_settings_state(UserSettings())
    def _get_workspace_path_safe(self) -> Path:
        return self._ws
class _StubTheme:
    def style_toplevel(self, _w) -> None:
        pass
    def style_text_widget(self, _w) -> None:
        pass
class TestV143Improvements(unittest.TestCase):
    def test_exact_4000_vs_4001_compaction_boundary(self) -> None:
        exact_4000 = 'x' * 4000
        over_4001 = 'x' * 4001
        for body, expect_compacted in ((exact_4000, False), (over_4001, True)):
            raw_native = {
                'role': 'assistant',
                'tool_calls': [{
                    'id': 'c_bound',
                    'function': {'name': 'write_file', 'arguments': json.dumps({'path': 'b.py', 'content': body})},
                }],
            }
            msg, saved = sanitize_assistant_message_with_metrics(raw_native)
            out_content = json.loads(msg['tool_calls'][0]['function']['arguments'])['content']
            if expect_compacted:
                self.assertGreater(saved, 0)
                self.assertIn('WRITE STATUS: PENDING', out_content)
            else:
                self.assertEqual(saved, 0)
                self.assertEqual(out_content, body)
            raw_inline = {'role': 'assistant', 'content': f'<file path="b.py">{body}</file>'}
            imsg, isaved = sanitize_assistant_message_with_metrics(raw_inline, inline_written=['b.py'])
            if expect_compacted:
                self.assertGreater(isaved, 0)
                self.assertIn('WRITE STATUS: SUCCESS', imsg['content'])
            else:
                self.assertEqual(isaved, 0)
                self.assertIn(body, imsg['content'])
    def test_append_file_content_parameter_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            target = ws / 'notes.txt'
            target.write_text('hello', encoding='utf-8')
            cfg = RuntimeConfig(workspace_dir=ws)
            wt = WorkspaceTools(cfg, _FakeLockManager(), _FakeVerificationManager(), EventBus())
            bad_cases = [
                ({'path': 'notes.txt'}, 'missing_required_parameter'),
                ({'path': 'notes.txt', 'content': None}, 'missing_required_parameter'),
                ({'path': 'notes.txt', 'content': 123}, 'invalid_parameter_type'),
                ({'path': 'notes.txt', 'content': ['line']}, 'invalid_parameter_type'),
            ]
            for args, expected_err in bad_cases:
                res = json.loads(wt.execute('append_file', args))
                self.assertFalse(res.get('success', True))
                self.assertEqual(res.get('error'), expected_err)
                self.assertEqual(res.get('parameter'), 'content')
            self.assertEqual(target.read_text(encoding='utf-8'), 'hello')
            ok_empty = json.loads(wt.execute('append_file', {'path': 'notes.txt', 'content': ''}))
            self.assertEqual(ok_empty.get('status'), 'appended')
            self.assertEqual(target.read_text(encoding='utf-8'), 'hello')
    def test_gui_config_helpers_preserve_write_compaction_min_chars(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            win = _FakeWindow(ws)
            self.assertEqual(win._settings_state['write_compaction_min_chars'], 4000)
            apply_config_dict_to_state(win, {'workspace_dir': str(ws), 'write_compaction_min_chars': 3500})
            self.assertEqual(win._settings_state['write_compaction_min_chars'], 3500)
            cfg = build_runtime_config(win, require_model=False)
            self.assertEqual(cfg.write_compaction_min_chars, 3500)
            self.assertEqual(cfg.to_safe_dict()['write_compaction_min_chars'], 3500)
    def test_settings_dialog_roundtrip_write_compaction_min_chars(self) -> None:
        import gc, time
        root = None
        dlg = None
        last_err = None
        for _ in range(5):
            try:
                root = tk.Tk()
                root.withdraw()
                break
            except tk.TclError as err:
                last_err = err
                gc.collect()
                time.sleep(0.05)
        if root is None:
            self.skipTest(f'Tk display unavailable: {last_err}')
        try:
            with tempfile.TemporaryDirectory() as tmp:
                ws = Path(tmp)
                state = default_project_settings_state(UserSettings())
                state['write_compaction_min_chars'] = 3500
                dlg = SettingsDialog(root, _StubTheme(), state, workspace_dir=ws)
                self.assertEqual(dlg.var_write_compaction_chars.get(), '3500')
                dlg.var_write_compaction_chars.set('2800')
                collected = dlg._collect_and_validate()
                self.assertEqual(collected['write_compaction_min_chars'], 2800)
                dlg._reset_current_tab()
                self.assertEqual(dlg.var_write_compaction_chars.get(), '4000')
        finally:
            if dlg is not None:
                try:
                    dlg.destroy()
                except Exception:
                    pass
            if root is not None:
                try:
                    root.update_idletasks()
                    root.destroy()
                except Exception:
                    pass
    def test_apply_live_settings_hot_reloads_write_compaction_min_chars(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            cfg = RuntimeConfig(workspace_dir=ws, write_compaction_min_chars=4000)
            orch = ProjectOrchestrator(cfg)
            updated = RuntimeConfig(workspace_dir=ws, write_compaction_min_chars=3500)
            changes = orch.apply_live_settings(updated)
            self.assertIn('write_compaction_min_chars=3500', changes)
            self.assertEqual(orch.config.write_compaction_min_chars, 3500)
if __name__ == '__main__':
    unittest.main()
