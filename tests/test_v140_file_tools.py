"""Unit tests for LAPO v1.4.0 P0 file tools and Large-File Rewrite Guard."""
from __future__ import annotations
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from lapo.config import RuntimeConfig
from lapo.core.file_lock_manager import FileLockManager
from lapo.core.verification_manager import VerificationManager
from lapo.models import sha256_bytes
from lapo.tools.workspace_tools import WorkspaceTools
class TestV140FileTools(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = TemporaryDirectory()
        self.ws = Path(self._tmp.name)
        self.cfg = RuntimeConfig(workspace_dir=self.ws)
        self.cfg.ensure_orchestrator_dirs()
        self.locks = FileLockManager(self.cfg)
        self.verif = VerificationManager(self.cfg)
        self.tools = WorkspaceTools(self.cfg, self.locks, self.verif)
    def tearDown(self) -> None:
        self._tmp.cleanup()
    def test_read_file_line_numbers_and_ranges(self) -> None:
        (self.ws / "sample.txt").write_text("alpha\nbeta\ngamma\ndelta", encoding="utf-8")
        full = self.tools.execute("read_file", {"path": "sample.txt"})
        self.assertIn("1 | alpha\n", full)
        self.assertIn("4 | delta", full)
        ranged = self.tools.execute("read_file", {"path": "sample.txt", "start_line": 2, "end_line": 3})
        self.assertEqual(ranged, "2 | beta\n3 | gamma\n")
        (self.ws / "empty.txt").write_text("", encoding="utf-8")
        self.assertEqual(self.tools.execute("read_file", {"path": "empty.txt"}), "")
    def test_patch_file_line_prefix_hint(self) -> None:
        (self.ws / "a.py").write_text("x = 1\ny = 2\n", encoding="utf-8")
        self.tools.execute("read_file", {"path": "a.py"})
        res = json.loads(
            self.tools.execute(
                "patch_file",
                {"path": "a.py", "target_snippet": "1 | x = 1", "replacement_snippet": "x = 10"},
            )
        )
        self.assertIn("error", res)
        self.assertIn("line-number prefixes", res["error"])
        self.assertEqual((self.ws / "a.py").read_text(encoding="utf-8"), "x = 1\ny = 2\n")
    def test_multi_patch_file_atomic_success_and_failures(self) -> None:
        p = self.ws / "mod.py"
        original = "a = 1\nb = 2\nc = 3\nd = 2\n"
        p.write_text(original, encoding="utf-8")
        self.tools.execute("read_file", {"path": "mod.py"})
        orig_sha = sha256_bytes(p.read_bytes())
        stale = json.loads(
            self.tools.execute(
                "multi_patch_file",
                {
                    "path": "mod.py",
                    "expected_sha256": "0" * 64,
                    "patches": [{"target_snippet": "a = 1", "replacement_snippet": "a = 9"}],
                },
            )
        )
        self.assertIn("MULTI_PATCH_STALE_FILE", stale["error"])
        ambig = json.loads(
            self.tools.execute(
                "multi_patch_file",
                {
                    "path": "mod.py",
                    "patches": [
                        {"target_snippet": "a = 1", "replacement_snippet": "a = 9"},
                        {"target_snippet": "= 2", "replacement_snippet": "= 20"},
                    ],
                },
            )
        )
        self.assertIn("MULTI_PATCH_AMBIGUOUS_TARGET", ambig["error"])
        self.assertEqual(p.read_text(encoding="utf-8"), original)
        overlap = json.loads(
            self.tools.execute(
                "multi_patch_file",
                {
                    "path": "mod.py",
                    "patches": [
                        {"target_snippet": "a = 1\nb = 2", "replacement_snippet": "X"},
                        {"target_snippet": "b = 2\nc = 3", "replacement_snippet": "Y"},
                    ],
                },
            )
        )
        self.assertIn("MULTI_PATCH_OVERLAP", overlap["error"])
        self.assertEqual(p.read_text(encoding="utf-8"), original)
        ok = json.loads(
            self.tools.execute(
                "multi_patch_file",
                {
                    "path": "mod.py",
                    "expected_sha256": orig_sha,
                    "patches": [
                        {"target_snippet": "a = 1", "replacement_snippet": "a = 10"},
                        {"target_snippet": "c = 3", "replacement_snippet": "c = 30"},
                    ],
                },
            )
        )
        self.assertEqual(ok["status"], "multi_patched")
        self.assertEqual(ok["patches_applied"], 2)
        self.assertEqual(p.read_text(encoding="utf-8"), "a = 10\nb = 2\nc = 30\nd = 2\n")
    def test_append_file_create_and_append(self) -> None:
        r1 = json.loads(self.tools.execute("append_file", {"path": "report.md", "content": "# Header"}))
        self.assertEqual(r1["status"], "created_from_append")
        r2 = json.loads(self.tools.execute("append_file", {"path": "report.md", "content": "## Section 1"}))
        self.assertEqual(r2["status"], "appended")
        self.assertEqual((self.ws / "report.md").read_text(encoding="utf-8"), "# Header\n## Section 1")
    def test_large_file_rewrite_guard_write_and_inline(self) -> None:
        big = "\n".join(f"line_{i} = {i}" for i in range(320)) + "\n"
        created = json.loads(self.tools.execute("write_file", {"path": "big.py", "content": big}))
        self.assertEqual(created["status"], "ok")
        blocked = json.loads(self.tools.execute("write_file", {"path": "big.py", "content": big + "# end\n"}))
        self.assertIn("LARGE_FILE_REWRITE_BLOCKED", blocked["error"])
        written, errors = self.tools.extract_and_write_inline_files(f'<file path="big.py">\n{big}</file>')
        self.assertEqual(written, [])
        self.assertEqual(len(errors), 1)
        self.assertIn("LARGE_FILE_REWRITE_BLOCKED", errors[0]["error"])
        ok = json.loads(
            self.tools.execute(
                "write_file",
                {
                    "path": "big.py",
                    "content": big + "# intentional\n",
                    "allow_full_rewrite": True,
                    "rewrite_reason": "Major refactor",
                },
            )
        )
        self.assertEqual(ok["status"], "ok")
if __name__ == "__main__":
    unittest.main()
