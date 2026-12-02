"""Focused regression tests for LAPO v1.3.2 Fix #1: Verification Cache Safety."""
from __future__ import annotations
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from lapo.config import RuntimeConfig
from lapo.core.verification_cache import is_cacheable_verification_command, runner_runtime_fingerprint
from lapo.core.verification_manager import VerificationManager
from lapo.events import EventBus
class TestV132VerificationCacheSafety(unittest.TestCase):
    def test_only_recognized_local_commands_cached_by_default(self) -> None:
        ok_py, _ = is_cacheable_verification_command("python -m unittest discover -v")
        self.assertTrue(ok_py)
        ok_pytest, _ = is_cacheable_verification_command("python -m pytest -q")
        self.assertTrue(ok_pytest)
        ok_custom, reason_custom = is_cacheable_verification_command("python check_external_db.py")
        self.assertFalse(ok_custom)
        self.assertEqual(reason_custom, "unrecognized_python_command")
        ok_integ, reason_integ = is_cacheable_verification_command("python -m pytest tests/integration/test_api.py")
        self.assertFalse(ok_integ)
        self.assertEqual(reason_integ, "external_or_integration_command")
        ok_shell, reason_shell = is_cacheable_verification_command("python -m unittest && echo done")
        self.assertFalse(ok_shell)
        self.assertEqual(reason_shell, "shell_operator_not_cacheable")
        ok_optin, _ = is_cacheable_verification_command("python check_external_db.py", allow_custom_cache=True)
        self.assertTrue(ok_optin)
    def test_custom_and_integration_commands_not_cached_and_mutating_command_not_reused(self) -> None:
        with TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "custom_check.py").write_text("print('ok')\n", encoding="utf-8")
            (ws / "test_mutating.py").write_text(
                "import unittest\nfrom pathlib import Path\n"
                "class T(unittest.TestCase):\n"
                "    def test_write(self):\n"
                "        p = Path('generated_marker.txt')\n"
                "        cur = int(p.read_text()) if p.exists() else 0\n"
                "        p.write_text(str(cur + 1))\n"
                "        self.assertTrue(True)\n",
                encoding="utf-8",
            )
            cfg = RuntimeConfig(workspace_dir=ws)
            cfg.ensure_orchestrator_dirs()
            vm = VerificationManager(cfg, event_bus=EventBus())
            calls = []
            orig = vm.run_single_allowed_command
            def counting_run(cmd, *args, **kwargs):
                calls.append(cmd)
                return orig(cmd, *args, **kwargs)
            with patch.object(vm, "run_single_allowed_command", side_effect=counting_run):
                vm.run_phase_checks(1, ["python custom_check.py"])
                vm.run_phase_checks(1, ["python custom_check.py"])
                self.assertEqual(calls.count("python custom_check.py"), 2)
                mut_cmd = "python -m unittest discover -s . -p test_mutating.py -v"
                vm.run_phase_checks(1, [mut_cmd])
                vm.run_phase_checks(1, [mut_cmd])
                self.assertEqual(calls.count(mut_cmd), 2)
    def test_runner_runtime_fingerprint_distinguishes_runners(self) -> None:
        fp_u = runner_runtime_fingerprint("python -m unittest discover -v")
        fp_p = runner_runtime_fingerprint("python -m pytest -q")
        self.assertNotEqual(fp_u, fp_p)
if __name__ == "__main__":
    unittest.main()