"""Regression coverage for single-writer delivery without a running desktop."""

import queue
from contextlib import ExitStack
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "codex-chat"))
import create_chat  # noqa: E402
import delivery  # noqa: E402


THREAD = "11223344-1111-4222-8444-111111111111"
SUBMISSION = "11111111-2222-4333-8444-555555555555"
CLI_WARNING = f"Warning: message was queued, but could not resume thread {THREAD}: start a local daemon"


class TestDelivery(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.project = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(mock.patch.object(delivery.history, "desktop_cli", return_value="codex"))
        stack.enter_context(mock.patch.object(delivery.history, "codex_dir", return_value=self.project))
        stack.enter_context(mock.patch.object(delivery, "DESKTOP_GRACE", 0))
        stack.enter_context(mock.patch.dict(delivery._workers, {}, clear=True))
        receipt = subprocess.CompletedProcess(
            [], 0, f"Queued message {SUBMISSION} for thread {THREAD}.", CLI_WARNING,
        )
        self.cli = stack.enter_context(mock.patch.object(subprocess, "run", return_value=receipt))
        self.launch = stack.enter_context(mock.patch.object(delivery, "launch_worker"))
        self.launch.return_value = {"status": "started", "turn_id": "new"}
        self.db = sqlite3.connect(self.project / "queue_1.sqlite")
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE queued_items(id TEXT,thread_id TEXT)")

    def pending(self, *ids):
        self.db.executemany("INSERT INTO queued_items VALUES (?,?)", [(i, THREAD) for i in ids])
        self.db.commit()

    def send(self, mode="auto"):
        return delivery.send(self.project, {"id": THREAD}, "guide", mode)

    def test_steer_only_the_current_writer(self):
        link = delivery._workers[THREAD] = mock.Mock(closed=False)
        link.call.return_value = {"status": "steered", "turn_id": "turn"}
        self.assertEqual(self.send()["status"], "steered")
        self.cli.assert_not_called()
        link.call.assert_called_once_with({"id": THREAD, "message": "guide"}, timeout=15)
        self.send("next")
        self.assertEqual(link.call.call_count, 1)
        self.cli.assert_called_once()
        self.launch.assert_not_called()

    def test_lost_steer_receipt_is_never_queued_again(self):
        link = delivery._workers[THREAD] = mock.Mock(closed=False)
        link.call.side_effect = RuntimeError("reply lost")
        self.assertEqual(self.send()["status"], "unknown")
        self.cli.assert_not_called()

    def test_explicit_idle_reply_allows_one_queue_call(self):
        link = delivery._workers[THREAD] = mock.Mock(closed=False)
        link.call.return_value = {"status": "not_sent"}
        self.assertEqual(self.send()["status"], "dequeued")
        self.cli.assert_called_once()
        self.launch.assert_not_called()

    def test_desktop_mode_never_resumes_or_steers(self):
        link = delivery._workers[THREAD] = mock.Mock(closed=False)
        self.pending(SUBMISSION)
        self.assertEqual(self.send("desktop")["status"], "queued")
        self.assertNotIn("--resume", self.cli.call_args.args[0])
        link.call.assert_not_called()
        self.launch.assert_not_called()

    def test_wake_only_existing_submission_without_repeating_text(self):
        self.pending(SUBMISSION)
        self.assertEqual(self.send()["status"], "started")
        self.launch.assert_called_once_with(project=str(self.project), thread_id=THREAD, submission_id=SUBMISSION)
        self.cli.assert_called_once()

    def test_do_not_wake_another_queue_item_or_a_different_thread(self):
        self.pending(SUBMISSION, "earlier")
        self.assertEqual(self.send()["queue_state"], "other_messages")
        self.cli.return_value.stdout = f"Queued message {SUBMISSION} for thread {SUBMISSION}."
        self.assertNotIn("queue_state", self.send())
        self.launch.assert_not_called()

    def test_unknown_mode_rejected_before_any_side_effect(self):
        with self.assertRaises(ValueError):
            self.send("force")
        self.cli.assert_not_called()
        self.launch.assert_not_called()


class TestWorker(unittest.TestCase):
    def setUp(self):
        self.server = mock.Mock(thread_id=THREAD, active="turn")
        self.server.user_turns = {}
        self.page = {"data": [{"id": SUBMISSION, "clientUserMessageId": "client"}]}

    def test_steer_pins_the_turn_and_does_not_overtake_queue(self):
        command = {"id": THREAD, "message": "adjust"}
        self.server.rpc.return_value = self.page
        self.assertEqual(create_chat.steer(self.server, command)["status"], "not_sent")
        self.server.rpc.side_effect = [{"data": []}, {"turnId": "turn"}]
        self.assertEqual(create_chat.steer(self.server, command)["status"], "steered")
        method, args = self.server.rpc.call_args.args
        self.assertEqual((method, args["threadId"], args["expectedTurnId"]), ("turn/steer", THREAD, "turn"))

    def test_queue_changed_before_resume_or_another_writer_owns_it(self):
        self.server.rpc.return_value = {"data": []}
        self.assertEqual(create_chat.wake(self.server, THREAD, SUBMISSION)["queue_state"], "changed")
        self.server.rpc.assert_called_once()
        self.server.rpc.side_effect = [self.page, create_chat.RpcError("already has an active writer")]
        self.assertEqual(create_chat.wake(self.server, THREAD, SUBMISSION)["queue_state"], "waiting_for_owner")

    def test_wait_for_exact_client_id_before_reporting_started(self):
        self.server.rpc.side_effect = [self.page, {"thread": {"id": THREAD}}] * 2
        self.server.user_turns["unrelated"] = "other"
        self.server.receive.side_effect = queue.Empty
        self.assertEqual(create_chat.wake(self.server, THREAD, SUBMISSION)["status"], "queued")
        self.server.user_turns["client"] = "correct"
        self.assertEqual(create_chat.wake(self.server, THREAD, SUBMISSION)["turn_id"], "correct")

    def test_completion_of_first_turn_does_not_drop_next_turn(self):
        server = self.server
        server.completed = {"first"}
        server.active = None
        timeouts = []

        def receive(timeout):
            timeouts.append(timeout)
            if len(timeouts) == 1:
                server.active = "second"
            elif len(timeouts) == 2:
                server.active = None
            else:
                raise queue.Empty
            return {}
        server.receive.side_effect = receive
        create_chat.serve_turns(server, "first", None)
        self.assertIsNone(timeouts[1])
        self.assertGreater(timeouts[2], 0)


if __name__ == "__main__":
    unittest.main()
