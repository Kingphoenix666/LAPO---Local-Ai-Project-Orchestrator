"""Unit tests for LAPO v1.4.0 P2 Compaction Receipt clarity and safety regex compatibility."""
from __future__ import annotations
import json
import unittest
from lapo.core.orchestrator_guards import sanitize_assistant_message_with_metrics
from lapo.tools.tool_schemas import COMPACTION_STUB_RECEIPT_RE
class TestV140CompactionReceipt(unittest.TestCase):
    def test_write_file_receipt_clarity_and_regex_match(self) -> None:
        body = "def alpha():\n    return 1\n" + ("# padding line\n" * 300)
        raw_msg = {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {
                        "name": "write_file",
                        "arguments": json.dumps({"path": "src/demo.py", "content": body}),
                    },
                }
            ],
        }
        sanitized, saved = sanitize_assistant_message_with_metrics(raw_msg)
        self.assertGreater(saved, 0)
        compacted_content = json.loads(sanitized["tool_calls"][0]["function"]["arguments"])["content"]
        self.assertIn("NOT FILE CONTENT", compacted_content)
        self.assertIn("NOT project verification", compacted_content)
        self.assertIn("sha256=", compacted_content)
        self.assertIsNotNone(COMPACTION_STUB_RECEIPT_RE.search(compacted_content))
    def test_inline_file_receipt_clarity_and_regex_match(self) -> None:
        body = "# Report\n" + ("finding line\n" * 350)
        raw_msg = {
            "role": "assistant",
            "content": f'<file path="audit_reports/r.md">\n{body}</file>',
        }
        sanitized, saved = sanitize_assistant_message_with_metrics(
            raw_msg, inline_written=["audit_reports/r.md"]
        )
        self.assertGreater(saved, 0)
        txt = sanitized["content"]
        self.assertIn("WRITE STATUS: SUCCESS", txt)
        self.assertIn("NOT FILE CONTENT", txt)
        self.assertIn("NOT project verification", txt)
        self.assertIn("sha256=", txt)
        self.assertIsNotNone(COMPACTION_STUB_RECEIPT_RE.search(txt))
if __name__ == "__main__":
    unittest.main()
