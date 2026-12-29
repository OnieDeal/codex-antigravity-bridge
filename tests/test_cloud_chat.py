"""Cloud routing and receipt tests. No login, network or real threads required."""

import io
import json
import queue
import sqlite3
import subprocess
import sys
import tempfile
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
    def test_environment_catalog_prefers_sqlite_and_limits_output(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(
                cloud.history, "codex_dir", return_value=Path(tmp)):
            root = Path(tmp)
            old = {"data": [{"id": "asenvcfg_base", "name": "Default"}]}
            (root / ".codex-global-state.json").write_text(json.dumps({cloud.CATALOG: old}))
            self.assertEqual(cloud.environments({})["environments"], old["data"])
            entry = {"name": "Example", "id": ID + "~asenvcfg_example"}
            data = {"refreshedAt": 1700000000000, "userId": "private",
                    "data": [{**entry, "repositories": ["private"]}, *old["data"]]}
            db = sqlite3.connect(root / ".codex-global-state.sqlite")
            try:
                db.execute("CREATE TABLE settings(scope, key, value)")
                db.execute("INSERT INTO settings VALUES ('global',?,?)", (cloud.CATALOG, json.dumps(data)))
                db.commit()
            finally:
                db.close()
            result = cloud.environments({"search": "exam"})
            self.assertEqual(result["environments"], [entry])
            self.assertNotIn("private", json.dumps(result))
            self.assertEqual(cloud._environment({"environment": entry["id"]}), entry)
            self.assertEqual(cloud._environment({"environment": "EXAMPLE"}), entry)

    def test_cloud_create_rejects_ambiguous_and_invalid_destinations(self):
        entries = [{"id": "asenvcfg_" + n, "name": "Demo"} for n in ["a", "b"]]
        with (mock.patch.object(cloud, "_catalog", return_value={"data": entries}) as catalog,
              mock.patch.object(subprocess, "Popen") as start):
            for args in ({}, {"environment": "Demo"}, {"environment": ID}, {"environment": "unknown"},
                         {"target": ID}, {"environment": "asenvcfg_a", "model": "--other"},
                         {"environment": "asenvcfg_b", "effort": "typo"}):
                with self.assertRaises(ValueError):
                    cloud.create_chat({**args, "message": "x"})
            catalog.return_value["failures"] = 1
            with self.assertRaises(ValueError):
                cloud.create_chat({"environment": "asenvcfg_a", "message": "x"})
            with self.assertRaises(ValueError):
                cloud.send_chat({"target": ID, "environment": "Demo", "message": "x"})
            start.assert_not_called()

    def test_explicit_cloud_environment_and_model_overrides(self):
        env = {"id": ID + "~asenvcfg_example", "name": "Demo"}
        proc = mock.MagicMock()
        proc.stdout = io.BytesIO(b'\n'.join(json.dumps(x).encode() for x in (
            {"type": "thread.started", "thread_id": ID}, {"type": "turn.completed"})))
        proc.wait.return_value = 0
        args = {"model": "example-model", "effort": "high", "message": "text\n--help"}
        with (mock.patch.object(cloud, "_catalog", return_value={"data": [env]}),
              mock.patch.object(cloud.history, "desktop_cli", return_value="codex"),
              mock.patch.object(subprocess, "Popen", return_value=proc) as start):
            result = cloud.create_chat({**args, "environment": "demo"})
        start.assert_called_once()
        self.assertEqual(start.call_args.args[0][5:], ["--env", env["id"], "--model", "example-model",
                                                       "--effort", "high", "-"])
        proc.stdin.__enter__.return_value.write.assert_called_once_with(args["message"].encode())
        self.assertEqual((result["id"], result["status"]), (ID, "completed"))
        self.assertEqual(result["requested_effort"], "high")

    def test_selected_resume_stays_in_one_verified_console(self):
        def screen(status, draft="Ask Codex to do anything", sent=False):
            return ["› Old message", "• OK"] + (["› Hi"] if sent else []) + [
                "› " + draft, "", f"  {ID} · {status} · /workspace", " ? for shortcuts"]
        command = "/model gpt-6.2-sol --reasoning=xhigh"
        old, new = "GPT-6.2 Astra high", "GPT-6.2 Sol xhigh"
        args = {"target": ID, "model": "gpt-6.2-sol", "effort": "xhigh", "message": "Hi"}
        with (mock.patch.object(cloud, "_Console") as make,
              mock.patch.object(cloud, "_submit") as submit):
            term = make.return_value
            term.wait.side_effect = [screen(old), screen(old, command), screen(new),
                                     screen(new, "Hi"), screen(new, sent=True)]
            result = cloud.send_chat(args)
            self.assertEqual(result["status"], "submitted")
            self.assertEqual(result["model_status"], new)
            self.assertEqual([call.args[0] for call in term.pty.write.call_args_list],
                             [command, "\r", "\x1b[200~Hi\x1b[201~", "\r"])
            term.pty.write.reset_mock()
            term.wait.side_effect = [screen(old), screen(old, command), screen(old)]
            with self.assertRaises(RuntimeError):
                cloud.send_chat(args)
            self.assertEqual(term.pty.write.call_count, 2)
            submit.assert_not_called()
            for text in ("/quit", "!command", "body\x1b[201~"):
                with self.assertRaises(ValueError):
                    cloud.send_chat({**args, "message": text})

    def test_create_requires_new_thread_event(self):
        for event in ({"type": "thread.resumed", "thread_id": ID},
                      {"type": "thread.started", "thread_id": "bad"}, {"type": "turn.started"}):
            result = cloud._report(events(event, {"type": "turn.completed"}), None)
            self.assertEqual(result["status"], "unknown")
            self.assertIsNone(result["id"])
            self.assertIn("codex_cloud_list", result["warning"])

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
            self.assertEqual(result["model_status"], "Test model")
            self.assertEqual(result["messages"], [{"role": "user", "text": "第一行\n第二行"},
                                                   {"role": "assistant", "text": "收到"}])
            self.assertEqual(len(cloud.read_chat({"target": ID, "limit": 1})["messages"]), 1)
            with self.assertRaises(RuntimeError):
                cloud.read_chat({"target": OTHER})
        self.assertEqual(terminal.close.call_count, 3)
        terminal.key.assert_not_called()

    def test_reconnect_only_before_input(self):
        first, second = mock.Mock(), mock.Mock()
        first.wait.return_value = []
        second.wait.return_value = ["› Hi", "• OK", "› Prompt", f"{ID} · Test · /workspace"]
        second.title = "Test"
        with (mock.patch.object(cloud, "_Console", side_effect=[first, second]) as start,
              mock.patch.object(cloud.time, "sleep")):
            result = cloud.read_chat({"target": ID})
        self.assertEqual(result["id"], ID)
        self.assertEqual(start.call_count, 2)
        for console in (first, second):
            console.close.assert_called_once()
            console.pty.write.assert_not_called()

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
