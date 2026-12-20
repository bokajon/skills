"""Small JSON-RPC client for the installed local Codex app-server."""
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import threading
import time


class RpcError(RuntimeError):
    pass


class AppServer:
    def __init__(self):
        codex = shutil.which("codex")
        if codex is None:
            raise RpcError("codex executable not found on PATH")
        self.process = subprocess.Popen(
            [codex, "app-server", "--listen", "stdio://"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            encoding="utf-8", text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.messages = queue.Queue()
        self.sequence = 0
        threading.Thread(target=self._read, daemon=True).start()
        try:
            self.call("initialize", {"clientInfo": {"name": "stamped-attic", "version": "1.0"},
                                     "capabilities": {"experimentalApi": True}})
            self._send({"method": "initialized"})
        except BaseException:
            self.close()
            raise

    def _read(self):
        try:
            for line in self.process.stdout:
                self.messages.put(json.loads(line))
        except (OSError, ValueError) as error:
            self.messages.put(error)
        finally:
            self.messages.put(EOFError("app-server closed"))

    def _send(self, message):
        self.process.stdin.write(json.dumps(message, ensure_ascii=True) + "\n")
        self.process.stdin.flush()

    def call(self, method, params):
        self.sequence += 1
        request_id = self.sequence
        self._send({"id": request_id, "method": method, "params": params})
        deadline = time.monotonic() + 8
        while True:
            try:
                message = self.messages.get(timeout=max(0, deadline - time.monotonic()))
            except queue.Empty as error:
                raise RpcError(f"{method} timed out") from error
            if isinstance(message, Exception):
                raise RpcError(str(message))
            if message.get("id") != request_id:
                continue
            if "error" in message:
                raise RpcError(f"{method}: {message['error']}")
            return message["result"]

    def close(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.process.stdin.close()
        self.process.stdout.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def threads(self, **filters):
        cursor = None
        seen = set()
        while True:
            result = self.call("thread/list", {"limit": 100, "archived": False,
                                                "currentAccountOnly": True, **filters, "cursor": cursor})
            yield from result["data"]
            cursor = result.get("nextCursor")
            if not cursor:
                return
            if cursor in seen:
                raise RpcError("Repeated thread/list cursor")
            seen.add(cursor)

    def read(self, thread_id):
        thread = self.call("thread/read", {"threadId": thread_id, "includeTurns": False})["thread"]
        if thread["id"] != thread_id:
            raise RpcError("Unexpected thread identity")
        return thread

    def latest_turn(self, thread_id):
        result = self.call("thread/turns/list", {"threadId": thread_id, "limit": 1,
                                                      "itemsView": "full", "sortDirection": "desc"})
        return next(iter(result["data"]), None)


def desktop(thread):
    return thread.get("originator") == "Codex Desktop" and not thread.get("ephemeral")


def finished_message(message):
    if not isinstance(message, str):
        return False
    lines = message.replace("\r\n", "\n").strip().split("\n")
    settings = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "stamped-settings.json"
    closing = json.loads(settings.read_text(encoding="utf-8-sig"))["closing"] if settings.exists() else "Done."
    if closing not in ("Fertig.", "Done.") or lines[-1] != closing:
        return False
    if len(lines) > 1 and lines[-2].strip():
        return False
    # An unclosed fenced code block is not a closing paragraph.
    return sum(line.lstrip().startswith(("```", "~~~")) for line in lines[:-1]) % 2 == 0


def final_message(turn):
    if not turn or turn.get("itemsView") != "full":
        return None
    for item in reversed(turn.get("items", [])):
        if item.get("type") == "agentMessage":
            return item.get("text") if item.get("phase") == "final_answer" else None
    return None

