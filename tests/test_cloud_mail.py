"""Real Git transport between temporary clones. No accounts or external network."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import nullcontext
from unittest import mock

HERE = Path(__file__).resolve().parents[1] / "skills" / "codex-chat"
sys.path.insert(0, str(HERE))
import cloud_mail as mail  # noqa: E402
import mail_tools  # noqa: E402
import mcp_server  # noqa: E402


def git(root, *args):
    result = subprocess.run(["git", *args], cwd=root, capture_output=True)
    if result.returncode:
        raise AssertionError(result.stderr.decode(errors="replace")[:500])
    return result.stdout.strip()


@unittest.skipUnless(shutil.which("git"), "requires Git")
class MailTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        # Restoring the entire Windows environment can drop empty GIT_CONFIG_VALUE_* entries.
        for key, value in (("GIT_CONFIG_GLOBAL", str(self.root / "empty.gitconfig")),
                           ("GIT_CONFIG_NOSYSTEM", "1")):
            if key in os.environ:
                self.addCleanup(os.environ.__setitem__, key, os.environ[key])
            else:
                self.addCleanup(os.environ.pop, key)
            os.environ[key] = value
        self.remote = self.root / "shared.git"
        git(self.root, "init", "--bare", "--initial-branch=main", str(self.remote))
        self.c = mail.Mailbox("review-01", "codex", self.root / "first clone")
        self.a = mail.Mailbox("review-01", "antigravity", self.root / "other")
        for box in (self.c, self.a):
            git(self.root, "clone", str(self.remote), str(box.cwd))

    def cli(self, box, *args, body=None):
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(HERE / "cloud_mail.py"),
             box.task, box.side, *args],
            input=body, capture_output=True, encoding="utf-8", cwd=box.cwd,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_round_trip_and_resume_without_touching_the_worktree(self):
        root = self.c.cwd
        (root / "code.txt").write_text("base")
        git(root, "add", "code.txt")
        git(root, "-c", "user.name=test", "-c", "user.email=test@example.invalid",
            "commit", "-m", "main")
        git(root, "push", "origin", "HEAD:refs/heads/main")
        base = git(root, "rev-parse", "HEAD")
        (root / "private.txt").write_text("do not publish")
        git(root, "add", "private.txt")
        (root / "code.txt").write_text("work in progress")
        before = git(root, "status", "--porcelain")
        self.assertIsNone(self.cli(self.c, "read")["head"])
        receipt = self.cli(self.c, "post", "request", "--id", "c1", body="检查摘要\n保留标题")
        self.assertEqual(receipt["status"], "posted")
        self.assertEqual(self.a.read()["head"], receipt["head"])
        self.c.post(kind="progress", id="c2", text="Draft ready")
        inbox = self.cli(self.a, "read", "--limit", "1")
        self.assertEqual([r["id"] for r in inbox["messages"]], ["c2"])
        self.assertEqual(inbox["pending"][0]["text"], "检查摘要\n保留标题")
        self.assertFalse(self.c.read()["pending"])
        self.cli(self.a, "post", "reply", "--id", "a1", "--reply-to", "c1", "--text", "已核对")
        self.a.post(kind="request", id="a2", text="Review?")
        self.assertEqual(self.c.read()["pending"][0]["id"], "a2")
        self.c.post(kind="reply", id="c3", reply_to="a2", text="OK")
        self.a.post(kind="done", id="a3", text="All done")
        fresh = self.root / "fresh"
        git(self.root, "clone", str(self.remote), str(fresh))
        result = mail.Mailbox(self.c.task, "codex", fresh).read()
        self.assertEqual([r["id"] for r in result["messages"]], ["c1", "c2", "a1", "a2", "c3", "a3"])
        self.assertEqual(result["latest"]["antigravity"]["id"], "a3")
        self.assertEqual(result["pending"], [])
        self.assertEqual(git(self.remote, "ls-tree", "--name-only", self.c.ref), b"messages.jsonl")
        self.assertEqual(git(self.remote, "rev-parse", "main"), base)
        self.assertEqual(git(root, "symbolic-ref", "HEAD"), b"refs/heads/main")
        self.assertEqual(git(root, "status", "--porcelain"), before)
        self.assertFalse(mail.Mailbox("other-task", "codex", root).read()["messages"])

    def test_conflicts_and_replies(self):
        msg = dict(kind="request", id="c1", text="Please check")
        first = self.c.post(**msg)
        again = self.c.post(**msg)
        self.assertEqual(again["status"], "already_present")
        self.assertEqual(first["head"], again["head"])
        with self.assertRaises(ValueError):
            self.c.post(**dict(msg, text="Changed"))
        with self.assertRaises(ValueError):
            self.a.post(**msg)
        with self.assertRaises(ValueError):
            self.c.post(kind="reply", id="self", text="!", reply_to="c1")
        with self.assertRaises(ValueError):
            self.a.post(kind="reply", id="bad", text="!", reply_to="missing")
        self.a.post(kind="reply", id="a1", text="Received", reply_to="c1")
        with self.assertRaises(ValueError):
            self.a.post(kind="reply", id="a2", text="Again", reply_to="c1")
        self.assertEqual(len(self.c.read()["messages"]), 2)

    def test_racing_first_writes_and_lost_ack(self):
        real = self.c.git
        pushes = []

        def race(*args, **kwargs):
            if args[0] == "push":
                pushes.append(args)
                if len(pushes) == 1:
                    self.a.post(kind="blocked", id="a1", text="Waiting")
                real(*args, **kwargs)
                raise mail.GitError("lost acknowledgement")
            return real(*args, **kwargs)

        with mock.patch.object(self.c, "git", race):
            result = self.c.post(kind="progress", id="c1", text="Ready")
        self.assertEqual(result["status"], "already_present")
        self.assertEqual(len(pushes), 2)
        self.assertEqual([r["id"] for r in self.a.read()["messages"]], ["a1", "c1"])

    def test_foreign_branch_and_mismatched_push_target(self):
        (self.a.cwd / "other").write_text("keep me")
        git(self.a.cwd, "add", "other")
        git(self.a.cwd, "-c", "user.name=test", "-c", "user.email=test@example.invalid",
            "commit", "-m", "Other data")
        git(self.a.cwd, "push", "origin", "HEAD:" + self.c.ref)
        with self.assertRaisesRegex(ValueError, "in use"):
            self.c.post(kind="done", id="c1", text="No")
        git(self.c.cwd, "config", "remote.origin.mirror", "true")
        with self.assertRaisesRegex(ValueError, "Mirror"):
            self.c.post(kind="done", id="c1", text="No")
        git(self.c.cwd, "config", "remote.origin.pushurl", str(self.root / "wrong.git"))
        with self.assertRaisesRegex(ValueError, "matching origin"):
            self.c.post(kind="done", id="c1", text="No")
        self.assertEqual(git(self.remote, "ls-tree", "--name-only", self.c.ref), b"other")

    def test_denied_push_checks_first_and_does_not_resend(self):
        real = self.c.git
        calls = []

        def denied(*args, **kwargs):
            calls.append(args[0])
            if args[0] == "push":
                raise mail.GitError("denied")
            return real(*args, **kwargs)

        with mock.patch.object(self.c, "git", denied), self.assertRaisesRegex(mail.GitError, "unconfirmed"):
            self.c.post(kind="progress", id="c1", text="Draft")
        self.assertEqual(calls.count("push"), 1)
        self.assertEqual(calls.count("ls-remote"), 2)
        self.assertIsNone(self.a.read()["head"])

    def test_mcp_read_and_write_are_separate(self):
        args = dict(repository="example/demo", task="review-01", side="codex")
        read = mcp_server.TOOL_HANDLERS["cloud_mail_read"]
        send = mcp_server.TOOL_HANDLERS["cloud_mail_send"]
        with mock.patch.object(mail, "github_mailbox", return_value=nullcontext(self.c)) as factory:
            sent = send(dict(args, kind="request", id="c1", text="Check"))
            factory.assert_called_once_with("example/demo", "review-01", "codex")
        with mock.patch.object(mail, "github_mailbox", return_value=nullcontext(self.a)):
            data = read(dict(args, side="antigravity", limit=1))
            self.assertEqual(data["head"], sent["head"])
            self.assertEqual(data["pending"][0]["id"], "c1")


class ValidationTests(unittest.TestCase):
    def test_no_urls_paths_unknown_arguments_or_implicit_target(self):
        for repo in ("https://example.org/a/b", "../foo", "user/..", "a/b.git", "a/b/c",
                     "/tmp", "a/b?x", "user:secret@example.net/a", "", None):
            with self.assertRaises(ValueError), mail.github_mailbox(repo, "t", "codex"):
                self.fail("invalid repository was accepted")
        read = mail_tools.HANDLERS["cloud_mail_read"]
        args = dict(task="r", side="codex", repository="example/demo")
        with self.assertRaises(ValueError):
            read(dict(args, kind="reply"))
        with self.assertRaises(ValueError):
            read({"side": "codex", "task": "r"})
        for task in ("../main", "", "a.b", "a/b", "-x", "a" * 64, 100):
            with self.assertRaises(ValueError):
                mail.Mailbox(task, "codex")
        for limit in (0, 101, True, "1"):
            with self.assertRaises(ValueError):
                mail.Mailbox("t", "codex").read(limit)
        for changes in ({"kind": "other"}, {"kind": "reply"}, {"reply_to": "c1"},
                        {"text": " "}, {"text": "x" * 4001}, {"id": "a:b"}):
            with self.assertRaises(ValueError):
                mail.event(**dict(dict(side="codex", id="c", text="hello", kind="done"), **changes))

    def test_corrupt_histories_are_never_rewritten(self):
        row = dict(mail.event("codex", "request", "c1", "Question"), time="2026-01-01T12:00:00+00:00")
        line = json.dumps(row).encode()
        for data in (b"{", b"{}", b"[]", line + b"\n" + line,
                     line.replace(b"request", b"reply"), line.replace(b"codex", b"unknown")):
            with self.assertRaisesRegex(ValueError, "Invalid mailbox"):
                mail.parse_log(data)

    def test_mailbox_size_limit_precedes_git_object_writes(self):
        box = mail.Mailbox("demo", "codex")
        with mock.patch.object(box, "git") as run, self.assertRaisesRegex(ValueError, "full"):
            box.commit(None, b"x" * (mail.MAX_BYTES + 1))
        run.assert_not_called()

    def test_transient_read_failure_and_persistent_failure(self):
        box = mail.Mailbox("demo", "codex")
        with mock.patch.object(box, "git", side_effect=[mail.GitError(), b""]) as run:
            self.assertIsNone(box.read()["head"])
            self.assertEqual(run.call_count, 2)
        with mock.patch.object(box, "git", side_effect=mail.GitError) as run:
            with self.assertRaises(mail.GitError):
                box.read()
            self.assertEqual(run.call_count, 2)
