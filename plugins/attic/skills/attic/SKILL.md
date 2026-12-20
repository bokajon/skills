---
name: attic
license: MIT
description: Archive verified completed, check-marked chats on local Codex Desktop or ticked Claude Code Desktop sessions, deepest dependent sessions first. Use /attic to archive or /attic dry-run for a read-only preview. Never delete or archive open work.
compatibility: Windows Codex Desktop with local codex app-server, Python 3 and native Desktop thread tools. Claude Code Desktop with list_sessions, archive_session and set_pinned.
metadata:
  author: "Jakob Christensen"
  source: "https://jakobchristensen.com"
---

# Attic: archive ticked sessions

## Windows Codex Desktop

Install the complete skill folder including `scripts/`. Python 3 and the local Desktop-bundled `codex` executable must be on PATH. Use the same closing language as Stamped (set by its Windows installer, default `Done.`, German `Fertig.`).

- `/attic dry-run` or `/attic preview` runs only the read-only preview and never changes titles, pins or archive state. `/attic` or an explicit archive request authorizes archiving only verified candidates.
- Run `python scripts/attic_preview.py --current <CODEX_THREAD_ID>` from this skill directory. Require the exact current ID (environment or native current-thread context). The script pages through local app-server `thread/list`, reads each candidate via `thread/read`, checks its latest turn via `thread/turns/list`, and recursively checks spawned and attached dependent threads. It finds only leading ✅ titles whose latest successful final answer ends with the configured exact standalone paragraph. It rejects the current chat, active/error status, missing state and unfinished descendants. It sorts deepest first. `--only <id>` provides a read-only recheck of a single candidate. Use it for an isolated test.
- The standalone server sees persisted history, so `notLoaded` alone cannot establish that a chat is idle in the running Desktop app. For EVERY candidate and any dependencies, call the native local Codex Desktop `read_thread` tool with the explicit ID and `hostId: local`. Require status `idle` or `notLoaded` from that live host, exact title, matching latest completed turn ID, and no active flags or errors. Require the local `codex` kind. A missing, active, unknown or mismatched state keeps the candidate. A dry-run reports only candidates passing these live checks, and lists kept chats and why.
- Immediately before each archive, rerun the `--only` preview and re-read the candidate and any still-unarchived dependents on the live Desktop host. If a candidate now has an unarchived descendant, keep it until that descendant has safely been archived. A refused, changed or unverifiable descendant keeps its ancestors. If any dependent is the current chat, keep its ancestors as well. If a dependency is revealed that was absent from the initial preview, leave the parent and report it. Never archive the current chat.
- Use native `set_thread_archived` with `source: codex`, `hostId: local`, `archived: true` and the exact ID. This is the Desktop-mediated equivalent of app-server `thread/archive`. Do not send archive requests through a newly launched standalone server, since it cannot prove the live Desktop status. With no native tools, only a preliminary preview is possible. Count successes only and verify archived membership with the script's `--archived-check <id>` option. Use `set_thread_archived` with `archived: false` (equivalent to `thread/unarchive`) if the user requests restoration. No unpinning or deletion in Codex. Report archived and kept titles with reasons. A race between recheck and mutation cannot be made atomic by the available RPCs.

## Claude Code Desktop

The original procedure follows. For `/attic dry-run` or preview, stop after step 3 and report proposed archives, without unpinning or archiving anything.

The check mark in the title is the user's decision. Do not re-judge the session, ask nothing, just archive.

1. Call `list_sessions` with `limit` 500 (it has no paging). Ticked = the first character of `title` is `✓`. A check mark later in the title does not count. Descendants of a session = every row whose `startedBy` is its `sessionId`, and in turn their descendants, at any depth.
2. Candidates = ticked sessions that are not `isRunning` and whose `lastActivityAt` is at least 20 minutes before now. Read the current time from the system clock (a shell `date -u`), never guess it. A session with newer activity is still being used, whatever its title says: keep it and report it as "recently active". A pinned one stays a candidate: a check mark outweighs the pin.
3. Skip a candidate that has any descendant that is not ticked or is running: archiving a parent also archives its finished sub-sessions, and the app refuses it while one is working. Keep it and name that descendant in the report.
4. Archive every other candidate, deepest descendants first, one `archive_session` call each with reason "ticked". If the candidate is `pinned`, call `set_pinned` with pinned false on it first (the app refuses to archive a pinned session) and note it in the report. A ticked sub-session under a skipped parent is archived on its own. If a sub-session is refused (for example "still has live work", which `isRunning` does not always show), do not archive its ancestors either: list them as kept because of that sub-session. If a call comes back with a hook-rewritten input (it adds a `session` field), send it again once with exactly that input. On any other error do not retry: list the session with the error text.
5. Report in one short block: how many were archived (titles on one line), then which ones were unpinned first, then each kept ticked session with its reason (running, recently active, or the unticked or running descendant). If the call returned exactly 500 rows, add "older sessions were not checked". If nothing matched, say only "no ticked sessions".

Count only sessions whose `archive_session` call succeeded. The current session is not in the list: never archive it, and never call `delete_session`.
