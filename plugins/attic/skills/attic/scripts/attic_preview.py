"""Read-only Attic plan. The native Desktop tools supply the live-state gate and archive."""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from codex_rpc import AppServer, RpcError, desktop, final_message, finished_message

MARK = "\u2705"
SOURCES = ["cli", "vscode", "exec", "appServer", "subAgent", "subAgentReview",
           "subAgentCompact", "subAgentThreadSpawn", "subAgentOther", "unknown"]


def descendants(server, thread_id):
    found = {}
    pending = [thread_id]
    visited = set()
    while pending:
        parent = pending.pop()
        if parent in visited:
            continue
        visited.add(parent)
        for filters in ({"parentThreadId": parent}, {"attachedToThreadId": parent}):
            for child in server.threads(sourceKinds=SOURCES, **filters):
                child_id = child["id"]
                if child_id == thread_id:
                    raise RpcError("Cyclic thread dependency")
                if child_id not in found:
                    found[child_id] = child
                    pending.append(child_id)
    return found


def inspect(server, thread_id, current):
    if thread_id == current:
        return None, "current chat"
    match = list(server.threads(includedThreadIds=[thread_id], sourceKinds=SOURCES))
    if len(match) != 1:
        return None, "not an active local thread"
    thread = server.read(thread_id)
    name = thread.get("name") or ""
    if not desktop(thread) or not name.startswith(MARK):
        return None, "not a marked Codex Desktop chat"
    if "(handoff open)" in name.casefold() or thread.get("pinned") or thread.get("isPinned"):
        return None, "pending handoff or pinned"
    if thread.get("status", {}).get("type") not in ("idle", "notLoaded"):
        return None, "running or unknown status"
    turn = server.latest_turn(thread_id)
    if not turn or turn.get("status") != "completed" or turn.get("error") is not None:
        return None, "latest turn is not completed"
    if not finished_message(final_message(turn)):
        return None, "latest final answer has no closing paragraph"
    return {"id": thread_id, "title": name, "turnId": turn["id"]}, None


def plan(server, current, only=None):
    candidates = list(server.threads(sourceKinds=SOURCES, **(
        {"includedThreadIds": [only]} if only else {"searchTerm": MARK, "includeAttachedThreads": True})))
    kept = []
    ready = []
    for thread in candidates:
        thread_id = thread["id"]
        title = thread.get("name") or ""
        if not title.startswith(MARK):
            continue
        candidate, reason = inspect(server, thread_id, current)
        if reason:
            kept.append({"id": thread_id, "title": title, "reason": reason})
            continue
        children = descendants(server, thread_id)
        dependency_ids = []
        for child_id in children:
            child, reason = inspect(server, child_id, current)
            if reason:
                kept.append({"id": thread_id, "title": title, "reason": f"dependent {child_id}: {reason}"})
                break
            dependency_ids.append(child_id)
        else:
            candidate["dependencies"] = dependency_ids
            ready.append(candidate)
    # Descendant-first ordering. An ancestor must be kept if any descendant is kept.
    ready.sort(key=lambda t: len(t["dependencies"]))
    return {"preview": ready, "kept": kept, "note": "Live Desktop recheck required before archiving"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--current", default=os.environ.get("CODEX_THREAD_ID"))
    parser.add_argument("--only", help="Limit preview/recheck to one exact thread ID")
    parser.add_argument("--archived-check", help="Verify archive membership for one exact ID")
    args = parser.parse_args()
    if not args.current:
        parser.error("Current thread ID is required")
    try:
        with AppServer() as server:
            if args.archived_check:
                rows = list(server.threads(archived=True, includedThreadIds=[args.archived_check], sourceKinds=SOURCES))
                print(json.dumps({"id": args.archived_check, "archived": any(t["id"] == args.archived_check for t in rows)}))
            else:
                print(json.dumps(plan(server, args.current, args.only), ensure_ascii=True))
    except (OSError, RpcError, KeyError, ValueError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=True))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
