---
name: fresh
license: MIT
description: "Ends a long or finished session cleanly - writes a handoff file without asking, names the model and effort for the next session, numbers the sessions of one task (part 1, part 2, ...) so the newest is always clear, and offers a fresh one. Also resumes work from a handoff file or after a crash or stop: it checks the real state first, names every difference from the handoff, then continues. Use at a natural break when the context is large (about 150k tokens), after a pause of over an hour on a context of 60k tokens or more, when the user moves to a different task with unfinished work behind and the context is already large, after image-heavy work, or when a task is merged and other work follows. Also use it to resume, when a session starts from a handoff file or from handoff text pasted into its first message, or the user says to continue after a crash or stop. Not for sessions with nothing to carry over, and never before the current request is done."
metadata:
  author: "Jakob Christensen"
  source: "https://jakobchristensen.com"
---

# Fresh

Every message re-reads the whole context. Cached tokens are cheaper, but the cache expires after a pause (how soon depends on the tool and plan), and then the whole context is written again. A fresh session with a good handoff file is often cheaper than continuing (in a test, the first request after a 73-minute pause cost 0.63 dollars, against 0.045 dollars in a fresh session with a handoff). It is not more accurate: a test of 72 runs found no quality loss from a long context.

## When to run

Finish the user's current request first, then run this skill when any of these holds:

- The context is large: about 150k tokens. In Claude Code the optional hook (see Hook setup) reads the token count of the last model call from the transcript and adds a note at that limit. This skill ships no hook for Codex (whether Codex hooks can read the token count is not checked, the handoff itself was checked in Codex), so in Codex and other tools, or without the hook, count only a token figure the tool puts into your context or the user tells you. Never estimate one yourself.
- The user returns after a pause of over 60 minutes and the context is 60k tokens or more. Count this only when the hook note or message timestamps show it.
- The user moves to a different task while the old one has unfinished work or decisions worth keeping, and the context is already large. With a small context a new session is not cheaper: in a test, three small tasks in one session cost 29 % less than in three fresh sessions. A side question is not a new task.
- The work was image-heavy: in most tools images stay in context until it is compacted.
- The task is committed and merged, and the user goes on with other work. If nothing follows, this skill does not apply.
- The context was just compacted. Write only what is still known and mark the rest "unknown". Never fill a gap by guessing.

## Steps

1. **Draft the handoff** with every item below that applies. Write "none" only where you checked that nothing exists, "unknown" where you could not find out, and never invent a value. Every claim about the current state (names, branches, what is live, what a file is called) is read from disk while you write the handoff, otherwise it says "not checked".
   1. **Model and effort** for the next session as the first line under the title, both named, with one sentence why. If the user typed a model after the skill name (for example `/fresh opus`), that is the next session's model: it overrides the cheapest-model rule below and goes into the file, the card and the closing message as the user's choice. Otherwise respect any current user or project model requirements, including a requirement to keep the current model for a continuation. For a distinct new task, choose the cheapest model and effort that can do the next task well (a tier if you do not know its model names, and omit effort only for a tool that has none). Use deterministic local scripts and existing validated results for mechanical work before choosing a model for it. Name any steps that need a stronger model and why. Use a stronger model only when the work justifies it and it is authorized. If a check fails, escalate only the affected step.
   2. **State**, one line each: the goal, what is done, what is open, approaches that failed, decisions made in this conversation that are not recorded elsewhere, key findings from images, and the last check results. A recommendation or design premise the handoff passes on names the newest decision it rests on, checked against the project's decision log while writing.
   3. **Exact absolute paths** of the files the next session needs, with line numbers where a spot matters. Branch, worktree, last commit, uncommitted files, and running servers or background jobs. Never commit, stash or reset just to tidy up.
   4. **The commands that must be green** at the end, written out in full.
   5. **A checkable acceptance criterion**: one sentence or a short list saying when the work is done, and what is explicitly not part of it.
   6. **Links, not copies**: name where specs, plans, issues, commits and files live instead of copying them. Never paste file contents, code or diffs: the next session reads the files and runs `git diff` itself.
   7. **Recommended skills** for the next session, only ones you saw in this tool's skill list, "none" if the next session runs in another tool.
   8. **Series**: one line `Series: <task> · part N+1 · <topic> (this session is part N)` in the user's language, where the task is a name of two to four words that stays the same in every part (an emoji that leads this session's title, after any `✓`, belongs to the task name, so every part keeps it), and the topic is two or three words saying what part N+1 will do (so the sidebar shows the content, not only a number). N is the number after `part` in this session's title (`part 3`, or the user's word for it, the topic after it is ignored), or 1 if the title has no number (a title without a number is part 1: write it, do not ask). Read the title with your tool first (Claude desktop app: `get_session` with `"self"`). Only if it cannot be read at all, write "unknown" in the Series line. The closing message does not ask about it, and no number is guessed.
   9. **Away mode.** Only carry this forward if the user explicitly requested away mode or accepted an offer such as `touch-grass` and that mode is still active. A notice of absence, an unanswered offer or a decline leaves normal mode in place. For active away mode, the line `away mode on` stands right under the model line, together with the path of the away log if there is one. Every open step that would ask the user is rewritten as "take your recommendation and log it", and what only the user can do is listed as skipped. The same line opens the new session's prompt in step 4, and the session is started directly where the tool can (no one is there to click a card).
2. **Clean and save, without asking.** Re-read the draft and remove keys, tokens, passwords, cookies, secret URLs and any personal data the work does not need. Then save it in the folder the user's instruction files (such as `CLAUDE.md` or `AGENTS.md`) name for handoffs, else in the session's scratchpad or the system temp folder, outside the repository. Name it after the task, the next part number (zero-padded, as in `part-03`) and date and time. If that name exists, add a number, never overwrite. Then list the saved file with its size from a shell. The write tool's success message alone does not count as saved. If writing fails, or the next session cannot reach that path (another machine, a cloud agent), put the cleaned text in your reply instead. If your tool can rename the session (Claude desktop app: `set_session_title`), set its title to `✓ <task> · part N · <topic>` right now, in the same step as the save (keep the part number and topic the title already has, drop an old `(handoff open)`), so the check mark is already there when the user looks at the sidebar and every part of the series is numbered. Whether a session picked the handoff up is shown by the `Picked up by:` line in the file, not by the title.
3. **Offer the hook, once** (Claude Code only, skip this step in other tools, on a resume, and whenever one of these is true: the user-level `settings.json` already mentions `context-checkpoint.py`, the file `.hook-declined` exists in this skill's folder, neither `python3` nor `python` runs on the machine, or you already asked this session). Ask one yes/no question that opens with this skill's name (`/fresh`), in the user's language, using its question or button UI if it has one. It says in plain words what the hook does (it adds a note when the context is large or the user returns after a long pause, so the user does not pay unnoticed for a cache that expired), what it changes (one entry in the user-level `settings.json`, valid for every project, with a backup copy), and what a no costs (the skill then starts only when you notice the context is large yourself). Each option says what it means for the user. On a clear yes, follow Hook setup. On a no, create an empty `.hook-declined` file in this skill's folder so the question does not come back. If that write fails, just do not ask again this session. Any other reply installs nothing and creates no file.
4. **Close with one message**: which case above applied (one line). A recap of two or three sentences saying what is done, what is open and what was not checked. The selected model and effort, both by name, as in the file. Set both explicitly when starting the new session if your tool supports it. If the tool cannot set them, say so and use an authorized cheaper path when available. The file's full path, as a link where the tool renders links, and a first line for the new session, ready to paste, such as "Read <path> and continue." If the case was size or images and the user is still on the same task, add that compacting (`/compact` in Claude Code) is the alternative. After a pause or for a new task, recommend the fresh session. End the message with the offer. If your tool can start a session and the user has agreed once, for good, that follow-up sessions start without asking (a line in their rules file or their word in an earlier chat is enough), start the next part directly with the model and effort already set, never as a card to click, and ask nothing about it, also not in a closing box with buttons (in the Claude desktop app: `start_session` with initiation "user_asked", never "own_initiative", context "fresh", `model`, `effort`, `use_worktree` false so it starts in this session's folder, the ready-to-paste first line as `prompt`, and the goal, the series line and the handoff's path as `background`). Without that standing yes, if your tool can show a card that starts a new session on one click with the model and effort already set, use that card and ask nothing else about it, also not in a closing box with buttons (in the Claude desktop app: the same call with initiation "own_initiative"). The title of either start, under 60 characters, is the series line's `<task> · part N+1 · <topic>` with the model and effort in brackets after it, as in `Look 2.0 · part 7 · Zielbilder (Sonnet, medium)`, and carries no skill name (no `/fresh` prefix). Any other session you start for a part of the same task uses the same pattern. A standing yes covers the start, and the click on a card is the yes, so in both cases the old, large session does not need the extra turn that answering a question would cost. When you start the next session directly (no card), stamp the handoff in the same message as the start, as soon as the result gives the new session's title and id: write `Picked up by: <that title> (<that id>) at <date time>` directly under the file's title, then list the file with its size. The new session's resume step 2 recognizes its own id there and goes on. A second paste of the same path into another chat finds a line naming someone else and asks. Otherwise, if your tool can start a session, ask one yes/no question that opens with `/fresh`, so the user sees which skill is asking, and names both the model and the effort, using its question or button UI if it has one, and start it only on a yes. Otherwise say how to open a new session with that model and effort. Once the handoff is saved and nothing is uncommitted or waiting on the user, mark this session completed if your tool can (Claude desktop app: `mark_completed`), silently, so the one open session of the series is the newest part. Otherwise leave it open. Never archive it.

## Resume (a handoff file, or "continue" after a crash or stop)

Run this when a session starts from a handoff file or from handoff text pasted into its first message, or when the user says to continue after a crash or stop. Read the handoff file first, if there is one. For pasted text, open the file itself first (find it by its title line in the handoff folder): the `Picked up by:` line that step 2 checks is only in the file. A handoff or prompt with `away mode on` means the user is away: ask nothing in the steps below, take your recommendation wherever a step says to ask, and follow the away-mode skill (such as `touch-grass`) if it is installed.

1. **Name the session.** If the handoff has a `Series:` line and your tool can rename the session (Claude desktop app: `set_session_title`), set the title to the line's `<task> · part N+1 · <topic>` as your first action. Otherwise skip this.
2. **Stamp the handoff** (when you resume from a handoff file or its pasted text). If the file already has a line `Picked up by:` that names this session's own id, the starting session stamped it for you: go on. If it names another session, that session took it: tell the user which session (title and id) picked it up and when, and ask whether to continue anyway before you do anything else (this is the guard against pasting one handoff into two chats). Done when the user has answered. If there is no such line, write `Picked up by: <this session's title> (<session id>) at <date time>` directly under the file's title, then list the file with its size from a shell to show the write worked. Without a readable session id or title, write "unknown" for it.
3. **Close the old chat's loop** (only when your tool can search other sessions and rename them, otherwise skip). Find the session that wrote the handoff (Claude desktop app: `search_session_transcripts` with the handoff's file name, and take the hit that is not you and wrote the file). If the `stamped` skill is installed it may do the title and completion for you. If the title already starts with `✓ ` leave it. Otherwise in its title remove `(handoff open)` and put `✓ ` at the very start of the title, so the check mark is visible in the narrow sidebar (for example `✓ Login rebuild · part 4`), or add `✓ ` at the start if the marker is missing (`set_session_title` with that session's id. The app asks the user when the user set that title), then mark it completed (`mark_completed`). Never archive it. Done when the title starts with `✓ `, or when no session matches (say so in one line).
4. **Check the real state before you act.** Read, never change: `git status`, the current branch, the worktrees, the last commit against the one the handoff names, the last integration or build log if the project writes one, and running background jobs and servers. Also carry out every check the handoff says to do first (read another session's last report, look at a log) and name its result in your first message. Settle every point the handoff lists as not checked that the next step rests on (look it up, measure or run it) before you build on it, and name each result in your first message. Done when you have each value or "not found". Check every recommendation the handoff passes on against the newest lines of the decision log before acting on it. A newer decision wins, and say so.
5. **Name every difference from the handoff** in one short list (another commit, extra uncommitted files, a job still running or gone, a missing branch). Where the handoff and the real state disagree, the real state wins. If the next step is unclear after that, ask one question.
6. **Continue the interrupted step**: the handoff's first open item, or after a crash the last step the handoff or the transcript shows. Finish with the commands the handoff lists as must-be-green.
7. **Leave running processes and locked folders alone.** Report the process (its PID and command) or the folder and what it blocks, and go on with whatever does not depend on it. Never kill a process or force-delete a locked folder as a workaround.

## Hook setup (Claude Code only)

Install the hook only after a clear yes to the question in step 3 of the steps above, or when the user asks for the hook by name. A yes to a fresh session is not a yes to the hook: it changes the user-level settings for every project. If a `.hook-declined` file exists in this skill's folder and the user now asks for the hook, delete that file first.

1. If `context-checkpoint.py` is not in this skill's folder, create it there from the block at the end of this file, exactly as given.
2. Copy the user-level `settings.json` to `settings.json.bak-fresh` next to it (add a number if that exists) and keep that backup, then merge this into the settings, keeping every existing setting and hook and not adding the entry twice:

   ```json
   {"hooks": {"UserPromptSubmit": [{"hooks": [{"type": "command", "command": "python -I \"<absolute path to this folder>/context-checkpoint.py\""}]}]}}
   ```

   Use whichever of `python3` or `python` exists on the machine.
3. Check that the file is still valid JSON and that the script runs (`echo {} | python -I <path>` prints nothing and exits 0). If not, restore the backup and report. Tell the user the backup's path.

The limits are constants at the top of the script.

### context-checkpoint.py

```python
"""Claude Code only: UserPromptSubmit hook that nudges the agent to run /fresh.

Reads the last usage record of the session transcript. When the context is large, or the
prompt cache has probably expired on a sizeable context, it adds one short note for the agent.
Silent otherwise. Never blocks, never fails loudly."""
import json, os, sys
from datetime import datetime, timezone

BIG = 150_000       # tokens: the whole context is re-read on every turn
STALE_MIN = 60      # minutes of pause after which the prompt cache has probably expired
STALE_CTX = 60_000  # tokens: a pause only matters when the context is sizeable

def main():
    data = json.loads(sys.stdin.buffer.read().decode("utf8", "replace") or "{}")
    path = data.get("transcript_path")
    if not path or not os.path.exists(path):
        return
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        f.seek(max(0, size - 3_000_000))
        tail = f.read().decode("utf8", "ignore").splitlines()
    ctx = ts = None
    for line in reversed(tail):
        try:
            d = json.loads(line)
        except Exception:
            continue
        if d.get("isSidechain"):
            continue
        m = d.get("message")
        if isinstance(m, dict) and isinstance(m.get("usage"), dict):
            u = m["usage"]
            ctx = (u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0)
                   + u.get("cache_read_input_tokens", 0))
            if ctx == 0:
                ctx = None
                continue
            ts = d.get("timestamp")
            break
    if ctx is None:
        return
    gap = 0
    try:
        t = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        gap = (datetime.now(timezone.utc) - t).total_seconds() / 60
    except Exception:
        gap = 0  # unreadable timestamp: the size check still works
    note = None
    if ctx >= BIG:
        note = (f"Context checkpoint: the context is about {ctx // 1000}k tokens and is re-read on every turn. "
                "At the end of this turn, tell the user in one line why a fresh session pays off, "
                "then write the handoff file now by following the /fresh skill and, in the same turn, start the next part with start_session (a link to the handoff file never replaces the start). This note is an order: do not ask whether to write it and do not offer it.")
    elif gap >= STALE_MIN and ctx >= STALE_CTX:
        note = (f"Context checkpoint: the user was away for over {int(gap)} minutes, so the prompt cache has probably "
                f"expired and the context (about {ctx // 1000}k tokens) is now rewritten in full. "
                "Say so in one line and, if the topic changes or the task is done, write the handoff file now by following the /fresh skill: do not ask and do not offer it.")
    if note:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": note}}))

try:
    main()
except Exception:
    pass
```

## Credits

Four rules for the handoff contents build on Matt Pocock's handoff skill ([mattpocock/skills](https://github.com/mattpocock/skills), MIT license): links instead of copies and recommended skills (steps 1.6 and 1.7), removing secrets and saving the file outside the repository (step 2).
