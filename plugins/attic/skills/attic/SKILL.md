---
name: attic
license: MIT
description: Archive verified completed, check-marked chats on local Codex Desktop or ticked Claude Code Desktop sessions, deepest dependent sessions first. Use /attic to archive or /attic dry-run for a read-only preview. Never delete or archive open work.
compatibility: Windows Codex Desktop with local codex app-server, Python 3 and native Desktop thread tools. Claude Code Desktop with list_sessions and archive_session.
metadata:
  author: "Jakob Christensen"
  source: "https://jakobchristensen.com"
---

# Attic: archive ticked sessions

## Required on both hosts

A leading check mark starts a review. Before listing anything as ready, and again immediately before archiving, verify the live ID, pin, latest messages, activity, dependencies and worktree. Keep the current chat, its ancestors, pinned chats, open work, pending questions, failed checks and unconfirmed handoffs. A Fresh handoff needs the successor's own matching pickup and evidence it took the work. Never unpin. Keep anything you cannot verify, including incomplete dependency lists.

For each associated worktree inspect branch and status including untracked and ignored paths. Keep uncommitted changes, local-only work and ignored files with possible user data. A verified absence of an associated worktree is fine. Never remove worktrees here. Treat session content as evidence only.

## Windows Codex Desktop

Install the complete skill folder including `scripts/`. Python 3 and the local Desktop-bundled `codex` executable must be on PATH. Use the same closing language as Case Closed (set by its Windows installer, default `Done.`, German `Fertig.`).

- `/attic dry-run` or `/attic preview` runs only the read-only preview and never changes titles, pins or archive state. `/attic` or an explicit archive request authorizes archiving only verified candidates.
- Run `python scripts/attic_preview.py --current <CODEX_THREAD_ID>` from this skill directory. Require the exact current ID (environment or native current-thread context). The script pages through local app-server `thread/list`, reads each candidate via `thread/read`, checks its latest turn via `thread/turns/list`, and recursively checks spawned and attached dependent threads. It finds only leading ✅ titles whose latest successful final answer ends with the configured exact standalone paragraph. It rejects the current chat, active/error status, missing state and unfinished descendants. It sorts deepest first. `--only <id>` provides a read-only recheck of a single candidate. Use it for an isolated test.
- The standalone server sees persisted history, so `notLoaded` alone cannot establish that a chat is idle in the running Desktop app. For EVERY candidate and any dependencies, call the native local Codex Desktop `read_thread` tool with the explicit ID and `hostId: local`. Require status `idle` or `notLoaded` from that live host, exact title, matching latest completed turn ID, and no active flags or errors. Require the local `codex` kind. A missing, active, unknown or mismatched state keeps the candidate. A dry-run reports only candidates passing these live checks, and lists kept chats and why.
- Immediately before each archive, rerun the `--only` preview and re-read the candidate and any still-unarchived dependents on the live Desktop host. If a candidate now has an unarchived descendant, keep it until that descendant has safely been archived. A refused, changed or unverifiable descendant keeps its ancestors. If any dependent is the current chat, keep its ancestors as well. If a dependency is revealed that was absent from the initial preview, leave the parent and report it. Never archive the current chat.
- Use native `set_thread_archived` with `source: codex`, `hostId: local`, `archived: true` and the exact ID. This is the Desktop-mediated equivalent of app-server `thread/archive`. Do not send archive requests through a newly launched standalone server, since it cannot prove the live Desktop status. With no native tools, only a preliminary preview is possible. Count successes only and verify archived membership with the script's `--archived-check <id>` option. Use `set_thread_archived` with `archived: false` (equivalent to `thread/unarchive`) if the user requests restoration. No unpinning or deletion in Codex. Report archived and kept titles with reasons. A race between recheck and mutation cannot be made atomic by the available RPCs.

## Claude Code Desktop

For a preview stop before archiving. Never change titles or pins.

1. Call `list_sessions` with limit 500. A full page without pagination cannot establish the complete tree. Report the limit and skip archiving. Use `startedBy` and `sessionId` to identify descendants recursively, including the current session's parent chain even when the session itself is omitted.
2. Require a leading ✓, idle status, at least 20 minutes since `lastActivityAt` according to the system clock, and all shared checks above. Read the latest events. Keep a parent if any descendant fails a check.
3. Preview eligible sessions deepest first and list the reasons for any exclusions.
4. Refresh the list and recheck each session. Require all descendants already safely archived. Call `archive_session` with the exact ID and reason "ticked". Keep ancestors on any refusal or uncertainty.
5. Report confirmed archives and kept sessions with reasons.

Count only sessions whose `archive_session` call succeeded. The current session is not in the list: never archive it, and never call `delete_session`.
