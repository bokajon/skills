---
name: stamped
license: MIT
description: Seal a fully completed chat with a leading check mark and a short closing report. On local Windows Codex Desktop, the global Stop and UserPromptSubmit hooks set and clear the mark automatically. Use for finishing or sealing a session, never while work remains open.
compatibility: Windows Codex Desktop with Python 3, local codex app-server and trusted hooks; Claude Code Desktop with get_session, set_session_title and mark_completed.
metadata:
  author: "Jakob Christensen"
  source: "https://jakobchristensen.com"
---

# Stamped

Goal: a finished session says so where the user looks first, the title in the session list. The check mark goes at the start, because titles get cut off at the end in a narrow sidebar.

## Windows Codex Desktop

The global Stamped hooks use the official local app-server protocol. Install the entire skill folder (including `scripts/`), ensure Python 3 and the Desktop-bundled `codex` executable are on PATH, then run `python scripts/install_windows.py --closing Done.` (use `--closing Fertig.` for German) from this skill folder. Run the installer only with the user's approval to change global instructions and hooks. It preserves existing hook groups and creates a backup. Review and trust the two new command hooks in Codex (`/hooks` in the CLI where available, or the Desktop hook review). Restart the app if the configuration is not refreshed. Do not edit the hook trust records yourself.

For every completed task, apply the conditions below and end with the configured closing word as its own plain final paragraph. The synchronous Stop hook reads `last_assistant_message`, reads the exact local session and its latest turn, and prepends `✅ ` to its existing name using `thread/name/set`. It normalizes repeated leading ticks. A new user prompt removes the leading completion mark before the agent responds. A Stop without the closing paragraph also removes a stale mark. If the title is absent or the session cannot be identified, the hook leaves it alone. Never infer completion from an old tick. The hook relies on the closing paragraph as the agent's assertion that every completion condition was checked. The separate Attic skill checks the completed turn again before archiving.

On Windows Codex Desktop, the Stop hook performs the rename after the final response. Do not use the legacy Claude tools or claim a separate completion marker. If hooks are unavailable or pending trust, report that. To seal another chat, use the native Desktop read and title tools only after verifying the latest successful final answer and no open work. Use the same `✅ ` prefix. Never archive in Stamped.

## When to seal

Seal only when all of this holds. Read each point from the current state, never assume it. A point that cannot be verified counts as failing.

- Every deliverable the user asked for was completed and shown, or explicitly declined or deferred by the user. Nothing was silently skipped.
- Nothing is waiting for the user: no open question, no approval, no failed check, no tool failure or skipped mandatory step.
- **Handed-over points do not block.** An open point that is written down with a date in the project's open-points file (or an equivalent open list the project keeps) counts as handed over: it does not block the seal, and it stays in the closing report as a line of its own marked with the attention colour. A point that is only said in the chat, or has no date or no list entry, is still an open point.
- **Series parts.** A session that is one part of a numbered series (title ending in `part N` or `Part N`, or `Teil N`, with a follow-up session that the app lists as started by it, `startedBy` in `list_sessions` with `linked: true`) may be sealed when its own part is committed and integrated, the state is clean, and the follow-up session is running or finished. The follow-up carries the rest, so the part does not wait for it. Name the follow-up and what it carries in the report. A part with no follow-up, or one whose follow-up failed or was never started, is judged by the points above alone.
- No background task, build or test run is still running, and the checks reflect the latest edits.
- In a git repository with file changes: `git status` is clean (no uncommitted edits or unintended untracked files) and any requested push, merge or deploy has completed. Skip this point if the session changed no files.

**Turns started by an event.** A turn that a notification started (a child session finished, or any other automated event) seals the session by the same checks when it ends with nothing open. Do not wait for the user to come back. The usual closing report is not repeated if the earlier turn already gave it.

If one point fails, do not seal. Say which point and keep the title as it is. A check mark already on a title is not evidence that the work is finished: always check again.

## Claude Code Desktop

Use the existing procedure below. The Claude session tools, `✓` prefix and localized closing report remain compatible. The Windows Codex installer is unnecessary on Claude.

## Steps

**Claude Code Desktop.** The tools in steps 1 and 2 are often deferred: if their schemas are not loaded yet, load them first in one call (`ToolSearch` with `select:` and the three tool names), and do not skip a step because the tool looked unavailable. Writing the closing word without doing steps 1 and 2 is the one failure this skill exists to prevent.

1. **Title.** Read the current title (`get_session` with `session_id: "self"`). If it cannot be read, do not invent one: skip this step and say so in the notice line. Otherwise call `set_session_title` with `✓` (U+2713), one space and the old title, nothing else changed. If the title already starts with `✓` (with or without a space), skip only this rename and continue with step 2. If the title ends in a handoff marker such as `(handoff open)`, keep that suffix as it is: another skill owns it, and a written handoff does not block sealing. If the app asks the user to approve the new title, wait for the answer. If it is denied or does not come, leave the title unchanged and note it.
2. **Complete.** If `mark_completed` exists, call it for this session without narrating the call. Never archive the session.
3. **Report.** End the final message with a very short bullet report, one line per point (what was done, what was checked, what the user explicitly deferred), then `Done.` as its own last paragraph. If a tool in step 1 or 2 is missing, unreadable or denied, put one line before the report that names exactly what was not changed. Write the notice, the report and the word in the user's language (German: `Fertig.`). The report and the word come only when everything is finished, never while a question is open, and only after a pending title approval has been answered.

## Sealing another session

Read its last messages first (`list_events`). If you cannot inspect that session, do not seal it. Check the conditions above against what you read, then run steps 1 and 2 with its session id instead of `"self"`. This includes unticked leaves of a chain of series parts: read each one's events, apply the handed-over rule and the series rule above to it, and seal it when they hold. A leaf is the last session of a chain, so it has no follow-up: it is judged by the first three points and the handed-over rule alone, and its dated open points stay in the report. Sealing leaves lets a skill that archives ticked sessions reach the ticked parents above them. Tell the user the result in one line. Do not write `Done.` or the bullet report for the current session unless the current session is also finished.

## If work continues after sealing

The check mark says "finished now", and a skill that archives ticked sessions may act on it while the user is still writing. So when the user comes back and gives new work in a session whose title starts with `✓`, take the mark off first: `get_session` with `session_id: "self"`, then `set_session_title` with the same title minus the `✓` and its space, before anything else. A pure side question about the finished work does not count as new work. Write no new `Done.` until the new work is finished too, then seal again with the steps above.

## Works with

Other skills may call this one: a handoff skill sealing the session it hands over from, a "can I close this chat" check on a green result, an away-mode report at its end, a session-tidying skill reading the check mark as one more sign of "finished". Claude integrations keep using `✓ `. On Codex use the configured closing paragraph and Stamped hook to set `✅ `.
