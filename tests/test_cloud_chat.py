"""Cloud routing and receipt tests. No login, network or real threads required."""

import io
import json
import queue
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "codex-chat"))
import cloud_chat as cloud  # noqa: E402
import mcp_server  # noqa: E402


ID = "00112233-4455-6677-8899-aabbccddeeff"
OTHER = "11112233-4455-6677-8899-aabbccddeeff"


def events(*rows):
    stream = queue.Queue()
    for item in rows:
        stream.put(item)
    stream.put({"type": "exit", "code": 0})
    return stream


class TestCloud(unittest.TestCase):
    def test_local_project_and_title_cannot_route_a_cloud_send(self):
        with mock.patch.object(subprocess, "Popen") as start:
            for args in (
                {"message": "x", "target": "same title"},
                {"message": "x", "target": ID, "project_name": "Local"},
                {"message": "x", "target": ID, "delivery": "auto"},
                {"message": "", "target": ID},
                {"message": "x", "target": "--last"},
            ):
                with self.assertRaises(ValueError):
                    mcp_server.TOOL_HANDLERS["codex_cloud_send"](args)
            start.assert_not_called()

    def test_cloud_list_matches_only_expanded_cloud_row(self):
        screen = [" Resume a previous session", "", "  › 5m ago   ☁ 云端示例", "", " ctrl+e expand"]
        expanded = screen.copy()
        expanded[2:4] = ["  ⌄ 5m ago   ☁ 云端示例", f"    │ Session:    ☁ 云端示例 ({ID})"]
        terminal = mock.Mock()
        terminal.wait.side_effect = [screen, expanded]
        with mock.patch.object(cloud, "_Console", return_value=terminal):
            self.assertEqual(cloud.list_chats({"search": "示例", "limit": 1}),
                             [{"scope": "cloud", "title": "云端示例", "id": ID}])
        terminal.key.assert_called_once_with("\x05")
        terminal.close.assert_called_once()
        self.assertIsNone(cloud._expanded(["", f"│ Session: 云端示例 ({ID})"], 0))

    def test_cloud_title_needs_a_unique_match(self):
        with mock.patch.object(cloud, "list_chats", return_value=[
            {"title": "test", "id": ID}, {"title": "test", "id": OTHER},
        ]):
            with self.assertRaisesRegex(ValueError, "one exact"):
                cloud.resolve_title("test")

    def test_transcript_requires_matching_status_and_excludes_composer(self):
        rows = [" >_ OpenAI Codex", "› 第一行", "  第二行", "", "• 收到", "  Worked for 2s • 23:06",
                "", "› Ask anything", "", f"  {ID} · Test model · /workspace", " ? help"]
        self.assertIsNone(cloud._frame(rows, OTHER))
        terminal = mock.Mock()
        terminal.title = "云端示例"
        terminal.wait.return_value = rows
        with mock.patch.object(cloud, "_Console", return_value=terminal):
            result = cloud.read_chat({"target": ID})
            self.assertEqual(result["messages"], [{"role": "user", "text": "第一行\n第二行"},
                                                   {"role": "assistant", "text": "收到"}])
            self.assertEqual(len(cloud.read_chat({"target": ID, "limit": 1})["messages"]), 1)
            with self.assertRaises(RuntimeError):
                cloud.read_chat({"target": OTHER})
        self.assertEqual(terminal.close.call_count, 3)
        terminal.key.assert_not_called()

    def test_invalid_preflight_stops_before_write(self):
        with (mock.patch.object(cloud, "read_chat", return_value={"scope": "local", "id": ID}),
              mock.patch.object(subprocess, "Popen") as start):
            with self.assertRaises(RuntimeError):
                cloud.send_chat({"target": ID, "message": "test"})
            start.assert_not_called()

    def test_single_send_stdin_and_matching_receipt(self):
        message = "hello\n第二行 --cloud"
        child = mock.Mock()
        child.stdin.__enter__ = mock.Mock(return_value=child.stdin)
        child.stdin.__exit__ = mock.Mock(return_value=False)
        child.stdout = io.BytesIO(b"\n".join(json.dumps(row).encode() for row in [
            {"type": "thread.started", "thread_id": ID}, {"type": "turn.started"},
            {"type": "item.completed", "item": {"text": "no transcript in receipt"}},
            {"type": "turn.completed"},
        ]))
        child.wait.return_value = 0
        with (mock.patch.object(cloud, "read_chat", return_value={"scope": "cloud", "id": ID}),
              mock.patch.object(cloud.history, "desktop_cli", return_value=Path("codex.exe")),
              mock.patch.object(subprocess, "Popen", return_value=child) as start):
            receipt = cloud.send_chat({"target": ID, "message": message})
        start.assert_called_once()
        argv = start.call_args.args[0]
        self.assertEqual(argv[1:], ["exec", "--cloud", "--json", "--skip-git-repo-check",
                                    "resume", ID, "-"])
        self.assertNotIn("--trust", argv)
        child.stdin.write.assert_called_once_with(message.encode())
        self.assertEqual(receipt["status"], "completed")
        self.assertNotIn("transcript", str(receipt))

    def test_never_report_success_without_confirming_thread(self):
        for data in (
            events({"type": "turn.completed"}),
            events({"type": "thread.started", "thread_id": OTHER}, {"type": "turn.completed"}),
            events({"type": "thread.started", "thread_id": ID}, {"type": "error"}),
        ):
            result = cloud._report(data, ID)
            self.assertEqual(result["status"], "unknown")
            self.assertIn("warning", result)

    def test_failed_and_long_running_turns(self):
        start = {"type": "thread.started", "thread_id": ID}
        turn = {"type": "turn.started"}
        self.assertEqual(cloud._report(events(start, turn, {"type": "turn.failed"}), ID)["status"], "failed")
        data = queue.Queue()
        data.put(start)
        data.put(turn)
        self.assertEqual(cloud._report(data, ID, timeout=0)["status"], "started")


if __name__ == "__main__":
    unittest.main()
