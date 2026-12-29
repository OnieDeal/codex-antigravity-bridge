"""Single-delivery follow-ups and private control pipes for this MCP's workers."""

import json
import queue
import re
import sqlite3
import subprocess
import sys
import threading
import time
from contextlib import closing
from pathlib import Path

import history


# Only workers created by this MCP instance can be steered. No socket, credentials
# or message spool. The worker continues its turn when its parent disconnects.
_workers = {}
DESKTOP_GRACE = 11.0
RECEIPT = re.compile(r"Queued message ([0-9a-fA-F-]{36}) for thread ([0-9a-fA-F-]{36})\.")


class Link:
    def __init__(self):
        self.process = subprocess.Popen(
            [sys.executable, "-B", "-X", "utf8", str(Path(__file__).with_name("create_chat.py")), "--worker"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.replies = queue.Queue()
        self.mutex = threading.Lock()
        self.closed = False
        threading.Thread(target=self._listen, daemon=True).start()

    def _listen(self):
        with self.process.stdout as stream:
            for line in stream:
                self.replies.put(line)
        self.closed = True
        self.replies.put(None)
        self.process.wait()
        self.process.stdin.close()
        for key, link in list(_workers.items()):
            if link is self:
                _workers.pop(key, None)

    def call(self, data, timeout):
        # Stdio MCP dispatches calls serially. Never reuse an uncertain response.
        with self.mutex:
            try:
                self.process.stdin.write(json.dumps(data).encode() + b"\n")
                self.process.stdin.flush()
                line = self.replies.get(timeout=timeout)
                if line:
                    return json.loads(line)
            except (OSError, ValueError, queue.Empty):
                pass
            self.closed = True
            raise RuntimeError("No worker receipt. Check the chat before retrying.")


def launch_worker(**params):
    link = Link()
    receipt = link.call(params, timeout=75)
    if "error" in receipt:
        raise RuntimeError(str(receipt))
    if receipt["status"] == "started" and not link.closed:
        _workers[receipt["id"]] = link
    return receipt


def queue_state(thread_id, submission_id):
    """Check IDs only. No direct writes to the Codex state or message store."""
    path = history.codex_dir() / "queue_1.sqlite"
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.4)) as db:
            row = db.execute(
                "SELECT count(*), count(CASE WHEN id=? THEN 1 END) "
                "FROM queued_items WHERE thread_id=?", (submission_id, thread_id),
            ).fetchone()
    except (OSError, sqlite3.Error, ValueError):
        return "unknown"
    if not row[1]:
        return "dequeued"
    return "alone" if row[0] == 1 else "other_messages"


def wait_for_desktop(thread_id, submission_id):
    end = time.monotonic() + DESKTOP_GRACE
    while True:
        state = queue_state(thread_id, submission_id)
        remaining = end - time.monotonic()
        if state != "alone" or remaining <= 0:
            return state
        time.sleep(min(0.5, remaining))


def send(project, summary, message, delivery="auto"):
    """Try the current owner first. A successful queue call is never repeated."""
    if delivery not in ("auto", "desktop", "next"):
        raise ValueError("delivery must be auto, desktop or next")
    thread_id = summary["id"]
    link = _workers.get(thread_id)
    if delivery == "auto" and link and not link.closed:
        try:
            reply = link.call({"id": thread_id, "message": message}, timeout=15)
        except RuntimeError as exc:
            return {**summary, "status": "unknown", "warning": str(exc)}
        if reply.get("status") != "not_sent":
            return {**summary, **reply}

    command = [str(history.desktop_cli()), "queue", "--thread", thread_id, "--message=" + message]
    if delivery != "desktop" and not summary.get("archived"):
        command.append("--resume")
    receipt = subprocess.run(
        command, cwd=project, capture_output=True, text=True, encoding="utf-8",
        errors="replace", stdin=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    stdout = receipt.stdout.strip()
    stderr = receipt.stderr.strip()
    if receipt.returncode:
        raise RuntimeError(f"codex queue failed ({receipt.returncode}): {stderr or stdout}")
    result = {**summary, "status": "queued"}
    if stdout:
        result["receipt"] = stdout
    if stderr:
        result["warning"] = stderr
    match = RECEIPT.search(stdout)
    if not match or match.group(2) != thread_id:
        return result

    submission_id = match.group(1)
    result["queued_submission_id"] = submission_id
    # Never auto-wake archived chats, older queue entries, or a different
    # daemon/remote server. Only compensate for the missing local daemon.
    can_wake = (delivery != "desktop" and not summary.get("archived")
                and "could not resume thread" in stderr and "start a local daemon" in stderr)
    state = wait_for_desktop(thread_id, submission_id)
    result["queue_state"] = state
    if state == "dequeued":
        result["status"] = "dequeued"
        if stderr:
            result["queue_warning"] = result.pop("warning")
    if state != "alone" or not can_wake:
        return result
    if link and not link.closed:
        # Check again after the grace period in case the previous turn just ended.
        result["queue_state"] = "waiting_for_owner"
        return result
    try:
        wake = launch_worker(project=str(project), thread_id=thread_id, submission_id=submission_id)
    except (OSError, RuntimeError) as exc:
        result["wake_error"] = str(exc)
        return result
    if wake["status"] == "started":
        result["queue_warning"] = result.pop("warning")
    result.update(wake)
    return result
