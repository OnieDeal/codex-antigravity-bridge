"""Exchange task messages via agent-mail/<task>. Requires Python 3.10+ and Git 2.31+."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
import re
import subprocess
import sys
import tempfile


SIDES = ("codex", "antigravity")
KINDS = ("progress", "request", "reply", "blocked", "done")
SLUG = r"[a-z0-9][a-z0-9_-]{0,62}"
REPOSITORY = r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}"
MAX_BYTES = 2_000_000


def slug(value):
    if not isinstance(value, str) or not re.fullmatch(SLUG, value):
        raise ValueError("Use 1-63 lowercase letters, digits, _ or -, starting with a letter or digit.")
    return value


def event(side, kind, id, text, reply_to=None):
    if side not in SIDES or kind not in KINDS:
        raise ValueError("Unknown sender or message kind.")
    if not isinstance(text, str):
        raise ValueError("Message text must be a string.")
    text = text.replace("\r\n", "\n").strip()
    if not 1 <= len(text) <= 4000:
        raise ValueError("Provide 1 to 4000 characters.")
    text.encode("utf-8")
    if kind == "reply":
        slug(reply_to)
    elif reply_to is not None:
        raise ValueError("Only replies accept reply_to.")
    return dict(id=slug(id), sender=side, kind=kind, text=text, reply_to=reply_to)


def parse_log(data):
    """Validate the entire log, including requests outside the recent-message window."""
    by_id, pending, latest = {}, {}, dict.fromkeys(SIDES)
    try:
        for line in data.splitlines():
            row = json.loads(line.decode("utf-8"))
            if not isinstance(row, dict) or set(row) != {"id", "sender", "kind", "text", "reply_to", "time"}:
                raise ValueError
            event(row["sender"], row["kind"], row["id"], row["text"], row["reply_to"])
            if not isinstance(row["time"], str) or not datetime.fromisoformat(row["time"]).tzinfo:
                raise ValueError
            if row["id"] in by_id:
                raise ValueError
            if row["kind"] == "request":
                pending[row["id"]] = row
            elif row["kind"] == "reply":
                request = pending.pop(row["reply_to"], None)
                if not request or request["sender"] == row["sender"]:
                    raise ValueError
            by_id[row["id"]] = latest[row["sender"]] = row
    except (ValueError, RecursionError):
        raise ValueError("Invalid mailbox history. Inspect the branch before writing.") from None
    return by_id, pending, latest


def oid(raw):
    value = raw.decode("ascii").strip()
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", value):
        raise ValueError("Unexpected Git object ID.")
    return value


class GitError(RuntimeError):
    """Never copy raw Git diagnostics (which can include credentials) into a chat."""


class Mailbox:
    def __init__(self, task, side, cwd=None):
        if side not in SIDES:
            raise ValueError("Specify codex or antigravity.")
        self.task, self.side, self.cwd = slug(task), side, cwd
        self.ref = "refs/heads/agent-mail/" + task

    def git(self, *args, data=b""):
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="Never")
        if self.cwd is not None:
            # A named GitHub repository must never inherit another checkout's paths.
            for key in ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE",
                        "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES"):
                env.pop(key, None)
        try:
            result = subprocess.run(["git", "--no-replace-objects", *args], input=data,
                                    capture_output=True, cwd=self.cwd, env=env, timeout=60)
        except subprocess.TimeoutExpired:
            raise GitError(f"Git {args[0]} timed out.") from None
        if result.returncode:
            raise GitError(f"Git {args[0]} failed. Check origin, connectivity and repository access.")
        return result.stdout

    def snapshot(self):
        # A transient remote failure is not an empty mailbox. Retry only the read.
        for attempt in range(2):
            try:
                refs = self.git("ls-remote", "--refs", "origin", self.ref).splitlines()
                if not refs:
                    return None, b""
                raw, name = refs[0].split(b"\t")
                if len(refs) != 1 or name != self.ref.encode():
                    raise ValueError("Ambiguous mailbox ref.")
                head = oid(raw)
                self.git("fetch", "--quiet", "--no-tags", "--no-write-fetch-head",
                         "--no-recurse-submodules", "origin", head)
                break
            except GitError:
                if attempt:
                    raise
        tree = self.git("ls-tree", "-z", head)
        if not re.fullmatch(rb"100644 blob [0-9a-f]+\tmessages\.jsonl\x00", tree):
            raise ValueError("Branch in use. Expected only a regular messages.jsonl file.")
        path = head + ":messages.jsonl"
        if int(self.git("cat-file", "-s", path)) > MAX_BYTES:
            raise ValueError("Mailbox exceeds size limit. Start another task.")
        return head, self.git("cat-file", "blob", path)

    def read(self, limit=10):
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("limit must be an integer from 1 to 100.")
        head, data = self.snapshot()
        rows, pending, latest = parse_log(data)
        return dict(task=self.task, head=head, messages=list(rows.values())[-limit:],
                    pending=[r for r in pending.values() if r["sender"] != self.side],
                    latest=latest)

    def commit(self, parent, data):
        if len(data) > MAX_BYTES:
            raise ValueError("Mailbox full. Start another task.")
        blob = oid(self.git("hash-object", "-w", "--stdin", data=data))
        tree = oid(self.git("mktree", data=f"100644 blob {blob}\tmessages.jsonl\n".encode()))
        parents = ["-p", parent] if parent else []
        return oid(self.git("-c", "user.name=Cloud Mail", "-c", "user.email=cloud-mail@example.invalid",
                            "commit-tree", tree, *parents, "-m", "Append task update"))

    def post(self, *, kind, id, text, reply_to=None):
        entry = event(self.side, kind, id, text, reply_to)
        target = self.git("remote", "get-url", "--push", "--all", "origin")
        if target != self.git("remote", "get-url", "origin"):
            raise ValueError("Use a single matching origin for reading and writing.")
        if self.git("config", "--bool", "--default", "false", "--get", "remote.origin.mirror").strip() != b"false":
            raise ValueError("Mirror repositories are not supported.")
        previous = None
        for attempt in range(5):
            head, data = self.snapshot()
            if previous and (previous[0] is not None and not head or not data.startswith(previous[1])):
                raise ValueError("History changed. Inspect the branch before retrying.")
            rows, pending, _ = parse_log(data)
            if id in rows:
                original = rows[id]
                if event(original["sender"], original["kind"], id, original["text"], original["reply_to"]) != entry:
                    raise ValueError("ID already used for different content.")
                return dict(status="already_present", id=id, branch=self.ref, head=head)
            if kind == "reply" and (reply_to not in pending or pending[reply_to]["sender"] == self.side):
                raise ValueError("No matching open request from the other side.")
            # Retry a racing append only after observing another writer's new head.
            if attempt == 4 or (previous and previous[0] == head):
                break
            if previous and previous[0]:
                self.git("merge-base", "--is-ancestor", previous[0], head)
            row = dict(entry, time=datetime.now(timezone.utc).isoformat())
            prefix = data + (b"\n" if data and not data.endswith(b"\n") else b"")
            new = self.commit(head, prefix + (json.dumps(row, ensure_ascii=False) + "\n").encode())
            try:
                self.git("push", "--no-follow-tags", "--recurse-submodules=no",
                         "--quiet", "origin", f"{new}:{self.ref}")
            except GitError:
                previous = head, data
                continue
            return dict(status="posted", id=id, branch=self.ref, head=new)
        raise GitError("Push unconfirmed. Read the same task and check branch permissions before retrying.")


@contextmanager
def github_mailbox(repository, task, side):
    """Use an isolated bare repo for MCP. Never accept a filesystem path or a remote URL."""
    if (not isinstance(repository, str) or not re.fullmatch(REPOSITORY, repository)
            or repository.endswith(("/.", "/..")) or repository.lower().endswith(".git")):
        raise ValueError("Use a GitHub owner/repo name without a URL or .git suffix.")
    url = f"https://github.com/{repository}.git"
    with tempfile.TemporaryDirectory(prefix="cloud-mail-") as tmp:
        box = Mailbox(task, side, tmp)
        box.git("init", "--bare", "--quiet")
        box.git("remote", "add", "origin", url)
        if box.git("remote", "get-url", "--all", "origin").strip() != url.encode():
            raise ValueError("Expected the specified GitHub HTTPS origin. Check Git URL rewrites.")
        yield box


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", help="GitHub owner/repo over HTTPS. Default: current checkout's origin")
    parser.add_argument("task", type=slug)
    parser.add_argument("side", choices=SIDES)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("read").add_argument("--limit", type=int, default=10)
    post = commands.add_parser("post")
    post.add_argument("kind", choices=KINDS)
    post.add_argument("--id", type=slug, required=True)
    post.add_argument("--reply-to", type=slug)
    post.add_argument("--text", help="Default: UTF-8 text on stdin")
    args = parser.parse_args()

    def execute(box):
        if args.command == "read":
            return box.read(args.limit)
        if args.text is None:
            raw = sys.stdin.buffer.read(16001)
            if len(raw) > 16000:
                raise ValueError("Input exceeds 16000 bytes.")
            text = raw.decode("utf-8")
        else:
            text = args.text
        return box.post(kind=args.kind, id=args.id, text=text, reply_to=args.reply_to)

    if args.repository is not None:
        with github_mailbox(args.repository, args.task, args.side) as box:
            return execute(box)
    return execute(Mailbox(args.task, args.side))


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False, indent=2))
    except (ValueError, RuntimeError, OSError) as exc:
        sys.exit(str(exc))
