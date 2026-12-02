"""
Automated tests for LAPO Vision (`inspect_image`) and multimodal history hygiene.
"""
from __future__ import annotations
import json
import struct
import unittest
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory
from lapo.config import RuntimeConfig
from lapo.core.file_lock_manager import FileLockManager
from lapo.core.multimodal import (
    append_text_to_message_content,
    compact_viewed_image_messages,
    content_to_plain_text,
)
from lapo.core.orchestrator import ProjectOrchestrator
from lapo.core.turn_executor import handle_tool_turn
from lapo.core.verification_manager import VerificationManager
from lapo.events import EventBus
from lapo.tools.tool_schemas import TOOLS_SCHEMA
from lapo.tools.workspace_tools import WorkspaceTools
def _make_solid_png(w: int = 32, h: int = 32, rgb: tuple[int, int, int] = (255, 0, 0)) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    px = bytes(rgb)
    raw = b"".join(b"\x00" + px * w for _ in range(h))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )
def _make_patterned_png(w: int = 96, h: int = 96) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    rows = []
    for y in range(h):
        row = bytearray([0])
        for x in range(w):
            row.append((x * 37 + y * 17) & 0xFF)
            row.append((x * 13 ^ y * 53) & 0xFF)
            row.append((x * 29 + y * 71) & 0xFF)
        rows.append(bytes(row))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(b"".join(rows)))
        + chunk(b"IEND", b"")
    )
class TestVisionInspectImage(unittest.TestCase):
    def test_1_schema_exposes_inspect_image(self) -> None:
        names = [t["function"]["name"] for t in TOOLS_SCHEMA]
        self.assertIn("inspect_image", names)
    def test_2_inspect_image_from_workspace_and_skills(self) -> None:
        with TemporaryDirectory() as td:
            root = Path(td)
            ws = root / "ws"
            skills = root / "skills"
            (ws / "assets").mkdir(parents=True)
            skills.mkdir(parents=True)
            (ws / "assets" / "part1.png").write_bytes(_make_solid_png(48, 24, (255, 0, 0)))
            (skills / "part2.png").write_bytes(_make_solid_png(20, 20, (0, 255, 0)))
            (ws / "code.py").write_text("print(1)\n", encoding="utf-8")
            cfg = RuntimeConfig(workspace_dir=ws, skills_dir=skills)
            cfg.ensure_orchestrator_dirs()
            bus = EventBus()
            lm = FileLockManager(cfg, event_bus=bus)
            vm = VerificationManager(cfg, event_bus=bus)
            tools = WorkspaceTools(cfg, lm, vm, event_bus=bus)
            res_ws = json.loads(
                tools.execute("inspect_image", {"path": "assets/part1.png", "question": "Check geometry"})
            )
            self.assertEqual(res_ws["status"], "image_attached")
            self.assertEqual(res_ws["source"], "workspace")
            self.assertEqual(res_ws["width"], 48)
            self.assertEqual(res_ws["height"], 24)
            res_sk = json.loads(
                tools.execute("inspect_image", {"path": "part2.png", "source": "skills"})
            )
            self.assertEqual(res_sk["status"], "image_attached")
            self.assertEqual(res_sk["source"], "skills")
            queued = tools.consume_pending_image_attachments()
            self.assertEqual(len(queued), 2)
            self.assertTrue(queued[0]["data_url"].startswith("data:image/"))
            self.assertEqual(tools.consume_pending_image_attachments(), [])
            bad_ext = json.loads(tools.execute("inspect_image", {"path": "code.py"}))
            self.assertIn("Unsupported image format", bad_ext["error"])
            bad_trav = json.loads(tools.execute("inspect_image", {"path": "../skills/part2.png"}))
            self.assertIn("error", bad_trav)
    def test_3_turn_executor_attaches_and_compacts_after_assistant_views(self) -> None:
        with TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "shot.png").write_bytes(_make_patterned_png(96, 96))
            cfg = RuntimeConfig(workspace_dir=ws)
            cfg.ensure_orchestrator_dirs()
            orch = ProjectOrchestrator(cfg)
            orch.phase_manager.create_plan([{"name": "P1", "prompt": "Inspect shot", "verification_commands": []}])
            orch._messages = [{"role": "user", "content": "Inspect shot.png"}]
            tc = {
                "id": "call_vis_1",
                "type": "function",
                "function": {"name": "inspect_image", "arguments": json.dumps({"path": "shot.png", "question": "Pattern?"})},
            }
            orch._messages.append({"role": "assistant", "content": "", "tool_calls": [tc]})
            handle_tool_turn(
                orch,
                native_tool_calls=[tc],
                text_tool_calls=[],
                inline_written=[],
                inline_errors=[],
                wrote_or_tested=False,
                consecutive_json_errors=0,
                file_edit_streak={},
                read_probe_streak=0,
                checks_passed_idle=False,
            )
            self.assertEqual(orch._messages[-1]["role"], "user")
            self.assertIsInstance(orch._messages[-1]["content"], list)
            types = [p["type"] for p in orch._messages[-1]["content"]]
            self.assertEqual(types, ["text", "image_url"])
            # Before assistant replies, compaction must keep the unviewed image intact
            compacted_before, _ = compact_viewed_image_messages(orch._messages)
            self.assertEqual(compacted_before, 0)
            self.assertIsInstance(orch._messages[-1]["content"], list)
            # Once assistant replies, compaction replaces base64 with compact receipt
            orch._messages.append({"role": "assistant", "content": "The screenshot shows a colorful pattern."})
            compacted_after, saved = compact_viewed_image_messages(orch._messages)
            self.assertEqual(compacted_after, 1)
            self.assertGreater(saved, 500)
            self.assertIsInstance(orch._messages[-2]["content"], str)
            self.assertIn("ORCHESTRATOR VISION COMPACTED", orch._messages[-2]["content"])
    def test_4_multimodal_helpers_safe_on_list_content(self) -> None:
        msg = {
            "role": "user",
            "content": [
                {"type": "text", "text": "Look at this"},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
            ],
        }
        plain = content_to_plain_text(msg["content"])
        self.assertIn("Look at this", plain)
        self.assertIn("[attached image]", plain)
        append_text_to_message_content(msg, "Extra note", rstrip_existing=True, sep="\n\n")
        self.assertIsInstance(msg["content"], list)
        self.assertIn("Extra note", msg["content"][0]["text"])
if __name__ == "__main__":
    unittest.main()