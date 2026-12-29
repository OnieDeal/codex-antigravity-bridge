"""Run a new or queued Codex turn and handle follow-ups on the same writer."""

import argparse
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from datetime import date
from pathlib import Path

import history


def launch(project, project_id, title, message, model=None, effort=None):
    from delivery import launch_worker

    return launch_worker(project=str(project) if project else None, project_id=project_id,
                         title=title, message=message, model=model, effort=effort)


def model_choices(rpc):
    models = []
    cursor = None
    while True:
        page = rpc("model/list", {"cursor": cursor})
        models.extend(page["data"])
        cursor = page.get("nextCursor")
        if not cursor:
            return models


def check_selection(catalog, model, effort):
    match = next(
        (entry for entry in catalog if model in (entry.get("id"), entry.get("model"))), None
    )
    if match is None:
        raise ValueError(f"Model {model!r} is not in the Codex account catalog.")
    levels = [item["reasoningEffort"] for item in match["supportedReasoningEfforts"]]
    if effort and effort not in levels:
        raise ValueError(f"{model} supports these effort levels: {', '.join(levels)}")


def set_chat_title(rpc, thread_id, title):
    # The first turn can start before the desktop's rollout metadata reaches disk.
    for delay in (0, 0.2, 0.5, 1, 2):
        if delay:
            time.sleep(delay)
        try:
            rpc("thread/name/set", {"threadId": thread_id, "name": title})
            return None
        except RuntimeError as exc:
            warning = str(exc)
            if not any(word in warning.lower() for word in ("empty", "rollout", "materializ")):
                break
    return warning


class RpcError(RuntimeError):
    """Definitive App Server rejection, distinct from an uncertain transport error."""


class AppServer:
    def __init__(self, cwd):
        self.process = subprocess.Popen(
            [str(history.desktop_cli()), "app-server", "--listen", "stdio://"],
            cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.inbox = queue.Queue()
        self.seq = 0
        self.thread_id = None
        self.active = None
        self.completed = set()
        self.user_turns = {}
        self.listen(self.process.stdout, "server")

    def listen(self, stream, source):
        def read():
            try:
                for line in stream:
                    self.inbox.put((source, line))
            finally:
                if source == "server":
                    self.inbox.put((source, None))
        threading.Thread(target=read, daemon=True).start()

    def send(self, obj):
        self.process.stdin.write(json.dumps(obj).encode() + b"\n")
        self.process.stdin.flush()

    def receive(self, timeout=None):
        source, line = self.inbox.get(timeout=timeout)
        if not line:
            raise RuntimeError("Codex App Server closed the connection")
        obj = json.loads(line)
        if source == "parent":
            return {"control": obj}
        method = obj.get("method")
        params = obj.get("params") or {}
        if self.thread_id and params.get("threadId") == self.thread_id:
            if method == "turn/started":
                self.active = params["turn"]["id"]
            elif method == "turn/completed":
                turn = params["turn"]["id"]
                self.completed.add(turn)
                if self.active == turn:
                    self.active = None
            elif method == "item/started" and params["item"]["type"] == "userMessage":
                self.user_turns[params["item"].get("clientId")] = params["turnId"]
        if method and "id" in obj:
            self.send({"id": obj["id"], "error": {
                "code": -32601, "message": "Interactive requests require a Codex client.",
            }})
        return obj

    def rpc(self, method, params):
        self.seq += 1
        self.send({"id": self.seq, "method": method, "params": params})
        while True:
            obj = self.receive()
            if obj.get("id") == self.seq and "method" not in obj:
                if obj.get("error"):
                    raise RpcError(f"{method}: {obj['error']}")
                return obj["result"]

    def close(self):
        self.process.stdin.close()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()


def started(thread_id, turn):
    return {"id": thread_id, "turn_id": turn, "status": "started", "owner": "bridge",
            "desktop_editable": "after_turn"}


def create(server, cwd, project, project_id, title, message, model, effort):
    rpc = server.rpc
    params = {"threadSource": "user", "ephemeral": False, "historyMode": "paginated"}
    if project_id is not None:
        params.update(cwd=project, projectId=project_id)
    if model or effort:
        catalog = model_choices(rpc)
    if model:
        check_selection(catalog, model, effort)
        params.update(model=model, allowProviderModelFallback=False)
    created = rpc("thread/start", params)
    tid = server.thread_id = created["thread"]["id"]
    first_turn = {"threadId": tid, "input": [{"type": "text", "text": message}]}
    if effort:
        check_selection(catalog, created["model"], effort)
        first_turn["effort"] = effort
    turn = rpc("turn/start", first_turn)["turn"]["id"]
    warning = set_chat_title(rpc, tid, title)
    receipt = {
        **started(tid, turn), "project": project, "project_id": project_id,
        "cwd": created["thread"].get("cwd") or cwd,
        "model": created.get("model"), "requested_effort": effort,
    }
    if warning:
        receipt.update(requested_title=title, warning=warning)
    else:
        receipt["title"] = title
    return receipt


def wake(server, thread_id, submission_id):
    # Resume auto-drains the queue on current builds. Never submit the text again.
    server.thread_id = thread_id
    target = {"threadId": thread_id}
    waiting = {"id": thread_id, "status": "queued"}
    page = server.rpc("thread/queue/list", {**target, "limit": 2})
    if [item["id"] for item in page["data"]] != [submission_id] or page.get("nextCursor"):
        return {**waiting, "queue_state": "changed"}
    client = page["data"][0].get("clientUserMessageId")
    if not client:
        return {**waiting, "queue_state": "unconfirmed"}
    try:
        resumed = server.rpc("thread/resume", {**target, "excludeTurns": True})
    except RpcError as exc:
        if "active writer" in str(exc):
            return {**waiting, "queue_state": "waiting_for_owner"}
        raise
    if resumed["thread"]["id"] != thread_id:
        raise RuntimeError("Unexpected thread on resume")
    deadline = time.monotonic() + 3.0
    while client not in server.user_turns:
        try:
            server.receive(timeout=max(0, deadline - time.monotonic()))
        except queue.Empty:
            return {**waiting, "queue_state": "unconfirmed"}
    return {**started(thread_id, server.user_turns[client]), "queue_state": "resumed"}


def steer(server, command):
    skipped = {"status": "not_sent"}
    if command.get("id") != server.thread_id or not server.active:
        return skipped
    turn = server.active
    target = {"threadId": server.thread_id}
    # Preserve the order of any messages already waiting for the next turn.
    pending = server.rpc("thread/queue/list", {**target, "limit": 1})
    if pending["data"] or server.active != turn:
        return skipped
    try:
        reply = server.rpc("turn/steer", {
            **target, "expectedTurnId": turn, "clientUserMessageId": str(uuid.uuid4()),
            "input": [{"type": "text", "text": command["message"]}],
        })
    except RpcError as exc:
        if "no active turn" in str(exc).lower():
            return skipped
        raise
    return {"status": "steered", "turn_id": reply["turnId"], "owner": "bridge"}


def serve_turns(server, turn, control):
    if turn not in server.completed and server.active is None:
        server.active = turn
    server.listen(control, "parent")
    # Codex may immediately start the next queued turn after turn/completed.
    # Observe that transition, then close promptly if the thread stays idle.
    idle_deadline = None
    while True:
        timeout = None
        if not server.active:
            if idle_deadline is None:
                idle_deadline = time.monotonic() + 0.7
            timeout = max(0, idle_deadline - time.monotonic())
        else:
            idle_deadline = None
        try:
            event = server.receive(timeout=timeout)
        except queue.Empty:
            return
        if "control" in event:
            try:
                reply = steer(server, event["control"])
            except RpcError as exc:
                reply = {"status": "rejected", "warning": str(exc)}
            try:
                print(json.dumps(reply), flush=True)
            except OSError:
                pass  # A disconnected MCP client must not interrupt a running turn.


def worker(control, project, thread_id=None, submission_id=None, **kwargs):
    cwd = project
    if project is None:
        parent = Path.home() / "Documents" / "Codex" / date.today().isoformat()
        parent.mkdir(parents=True, exist_ok=True)
        cwd = tempfile.mkdtemp(prefix="standalone-chat-", dir=parent)
    server = AppServer(cwd)
    timer = threading.Timer(65, server.process.kill)
    timer.daemon = True
    timer.start()
    reported = False
    try:
        server.rpc("initialize", {
            "clientInfo": {"name": "antigravity_codex_chat", "version": "1.4.0"},
            "capabilities": {"experimentalApi": True},
        })
        server.send({"method": "initialized"})
        if thread_id:
            receipt = wake(server, thread_id, submission_id)
        else:
            receipt = create(server, cwd, project, **kwargs)
        timer.cancel()
        reported = True
        try:
            print(json.dumps(receipt), flush=True)
        except OSError:
            pass
        if receipt["status"] == "started" or server.active:
            serve_turns(server, receipt.get("turn_id") or server.active, control)
    except Exception as exc:
        if not reported:
            print(json.dumps({"id": server.thread_id, "error": str(exc),
                              "retry": "Check the chat before retrying."}), flush=True)
    finally:
        timer.cancel()
        server.close()


if __name__ == "__main__":
    if sys.argv[1:] == ["--worker"]:
        # The command pipe may still be open when the final turn completes.
        control = os.fdopen(os.dup(sys.stdin.fileno()), "rb")
        worker(control, **json.loads(control.readline()))
    else:
        p = argparse.ArgumentParser()
        scope = p.add_mutually_exclusive_group()
        scope.add_argument("--project")
        scope.add_argument("--project-name")
        p.add_argument("--title", required=True)
        p.add_argument("--message", required=True)
        p.add_argument("--model")
        p.add_argument("--effort")
        from mcp_server import handle_codex_create

        arguments = {k: v for k, v in vars(p.parse_args()).items() if v is not None}
        print(json.dumps(handle_codex_create(arguments), ensure_ascii=False))
