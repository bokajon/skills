"""Global Codex command hook. Only the exact hook session is renamed."""
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from codex_rpc import AppServer, RpcError, desktop, finished_message

MARK = "\u2705"
PREFIX = re.compile(r"^(?:(?:\u2705|\u2713)\ufe0f?\s*)+")


def title_for(name, seal):
    base = PREFIX.sub("", name)
    if not base.strip():
        return name
    return MARK + " " + base if seal else base


def run(data):
    event = data.get("hook_event_name")
    if event not in ("Stop", "UserPromptSubmit"):
        return
    thread_id = data.get("session_id")
    if not isinstance(thread_id, str) or not re.fullmatch(r"[0-9a-fA-F-]{36}", thread_id):
        return
    env_id = os.environ.get("CODEX_THREAD_ID")
    if env_id and env_id != thread_id:
        return
    seal = event == "Stop" and finished_message(data.get("last_assistant_message"))
    with AppServer() as server:
        thread = server.read(thread_id)
        if not desktop(thread) or thread.get("parentThreadId"):
            return
        if not any(t["id"] == thread_id for t in server.threads(includedThreadIds=[thread_id])):
            return
        name = thread.get("name")
        if not isinstance(name, str) or not name.strip():
            return
        new_name = title_for(name, seal)
        if name == new_name:
            return
        # Stop runs before turn/completed. A persisted newer turn supersedes this Stop.
        if event == "Stop":
            latest = server.latest_turn(thread_id)
            if not latest or latest.get("id") != data.get("turn_id"):
                return
        if server.read(thread_id).get("name") != name:
            return
        server.call("thread/name/set", {"threadId": thread_id, "name": new_name})
        if server.read(thread_id).get("name") != new_name:
            raise RpcError("Title change could not be verified")


def main():
    try:
        run(json.load(sys.stdin))
    except (OSError, ValueError, KeyError, RpcError) as error:
        print(json.dumps({"systemMessage": f"Case Closed: {error}"}, ensure_ascii=True))
    else:
        print("{}")


if __name__ == "__main__":
    main()
