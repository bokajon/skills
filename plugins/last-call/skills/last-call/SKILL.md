---
name: last-call
license: MIT
description: "Saves the state of the work before the plan's usage limit (5-hour or weekly) cuts the session off, and picks it up cleanly after the reset. Reads the real numbers the tool reports, saves a handoff while there is still room, and after the reset checks what is really on disk before going on. Use when the user asks how much of the usage limit is left, says the limit is close or asks to save before it hits, when a note from this skill's hook or the tool warns about the usage limit, before starting several agents or a long unattended job, and when work goes on after a usage limit stopped it. Not for a full context window or a finished task (use fresh), not for explaining what used up the tokens, not for API rate limits in the user's own code."
metadata:
  author: "Jakob Christensen"
  source: "https://jakobchristensen.com"
---

# Last Call

A usage limit stops a session wherever it happens to be: between two edits, or with five agents still running. All sessions of the account stop at the same moment. Saving takes one file and costs little while there is room, and nothing at all can be saved by the model afterward.

Saving is not stopping. After the save the work goes on.

## Read the limit

Use only a number the tool reports. Never estimate it from tokens, message counts or how long the session has been running. `<skill>` below is this skill's folder. Use `python3` where `python` does not run.

| Where | How |
|---|---|
| Claude desktop app | the `get_usage` tool (load it first if it is deferred): `plan.windows` lists each limit with percent used and reset time |
| Claude Code in the terminal | `python "<skill>/scripts/limit.py" check`, which needs the status line copy from Setup. Without it the model cannot read the limit: ask the user for the numbers `/usage` shows |
| Codex | `python "<skill>/scripts/limit.py" check --tool codex`, from the figures Codex writes into its own session files after each reply |
| Other tools, API keys | not readable. Say so, and save when the user says the limit is close |

The script prints a verdict. For numbers from `get_usage` or from the user, take the first row that fits any one limit:

| Verdict | When | Do |
|---|---|---|
| save | 90 % used or more, or full within 20 minutes at the current pace | "Save now" |
| watch | 75 % used or more | "Watch" |
| ok | below that | answer in one line and carry on |
| unknown | no current number | say so, and what would make it readable |

A limit that covers one model only (such as a weekly limit for one model family) counts only while that model is in use. When it runs out, another model still works. The script's verdict covers every row it prints, so read the rows and leave out limits of models you are not using.

## Watch

1. Finish the current step before you begin another.
2. Start no new batch of agents and no long unattended job without a look at the numbers first. Before a batch, name the percentage and the reset time in one line. If the reset is less than an hour away, suggest starting the batch after it.
3. Read the limit again after each finished step.

## Save now

1. **Bring the work to a safe point.** Finish the edit you are in, so that no file is left half changed. Start no further agents. For agents and background jobs that are still running, note the name or ID, the task and where the result will be.
2. **Write the handoff.** If the `fresh` skill is installed, follow only its steps "Draft the handoff" and "Clean and save". Skip its remaining steps: a new session now would use up the same limit. Without `fresh`, write one file outside the repository with the goal, what is done, what is open, the exact next step, absolute paths, branch and last commit, uncommitted files, running agents and jobs, and the commands that must pass at the end. Leave out keys, passwords and personal data. Mark what you did not check.
3. **Add two lines under the title**: `Saved before: <which limit> at <percent>, resets <date and time>` and `Owner until picked up: <this session's title or ID>`.
4. **Check that the file exists** by listing it with its size.
5. **Tell the user in at most four lines**: the limit and its reset, the file as a link or path, what is still open, and which line of the table below applies.
6. **Carry on with the task** in small steps that each end in a usable state. After each step, update "done", "open" and "next step" in the same file. Commit only if the user or the project rules already allow it.

| Situation | What happens at the limit | Tell the user |
|---|---|---|
| Claude Code terminal, any limit that resets within 24 hours | it waits in the open session and goes on by itself after the reset | leave the session open and the computer awake |
| Claude desktop app, 5-hour limit | the limit card has the checkbox "Auto-continue when limits reset" | tick it, or write "continue" after the reset |
| Any tool, reset more than 24 hours away (often the weekly limit) | nothing goes on by itself | open the handoff after the reset, or continue from it now in another tool |
| Limit of one model only | other models still work | switch the model, or start a fresh session with one from the handoff |
| Codex and others | assume that nothing goes on by itself | write "continue" after the reset |

Buying extra usage and changing the plan are the user's business. Name the option only if they ask.

## After the reset

This applies when the tool goes on by itself, when the user says "continue" after a limit, and in a new session that starts from the handoff.

1. **Read the limit once.** Another limit can still be full: a fresh 5-hour window does not help while the weekly limit is used up.
2. **Check who owns the work.** Open the handoff if there is one. If its `Picked up by:` line names another session, that session has the work: say so and stop. This matters most in an old session that wakes up by itself after the user already went on elsewhere. In a new session, write that line yourself before you start, with the session's title or ID and the time.
3. **Look at the real state before you act**, read only: `git status`, the last commit, the file you were editing when the session stopped, and every agent and job that was running. Agents have usually stopped too. Check for each one whether its result exists, and never assume that it finished. In Claude Code, `python "<skill>/scripts/limit.py" cutoffs` lists the sessions a limit stopped in the last 14 days and what changed since, if the hooks are set up.
4. **Name the differences** from the handoff in a short list, or say that there are none. Where they disagree, the real state wins.
5. **Repeat only what is missing.** Before you repeat a step with an effect outside the folder (a push, a deploy, a message, a paid generation), check whether it already went through.
6. **Go on with the next step.** If the context is large and `fresh` is installed, suggest a new session from the handoff: after a long wait the old conversation has to be read in full again.

## Setup (Claude Code only, optional)

Without setup this skill works when it is started, and in the terminal the user has to read out the numbers. With it, the numbers are readable in the terminal, a note appears once per limit at each stage, and a session that is cut off leaves a note with its branch, commit and changed files, without the model's help.

Offer it once, when the user starts this skill in Claude Code and the user-level `settings.json` does not mention `limit.py`. Skip the offer if `.setup-declined` exists in this skill's folder, and create that file after a clear no. Ask one yes/no question that says what it changes: the status line and three hooks in the user-level `settings.json`, for every project, with a backup. Change nothing without a clear yes.

1. Install this skill at user level first if it sits in a project folder or a worktree, because the setup points at its path. Find a Python 3.9 or newer that runs. `<python>` below is its command, or its full path with forward slashes. Copy `settings.json` to `settings.json.bak-limit` next to it (add a number if that exists).
2. **Status line** (terminal only). If there is one, keep it and put the copy step in front of its command: `<python> "<skill>/scripts/limit.py" tee | <old command>`. If the old command consists of several commands, put it into a script file first. If there is none, use `<python> "<skill>/scripts/limit.py" line`.
3. **Hooks.** Merge these entries and keep all existing ones. `<script>` is the absolute path of `scripts/limit.py` with forward slashes. Keep the check whether the file exists: without it, a deleted skill folder would make Claude Code refuse every prompt. Keep the `args` form too: it starts Python without a shell. Through a shell, an unattended run usually ends before the cutoff note is written.

   ```json
   {"hooks": {
     "UserPromptSubmit": [{"hooks": [{"type": "command", "command": "<python>", "args": ["-c", "import os,runpy,sys;p=sys.argv[1];sys.argv=sys.argv[1:];os.path.isfile(p) and runpy.run_path(p,run_name='__main__')", "<script>", "hook"], "timeout": 15}]}],
     "PostToolUse": [{"hooks": [{"type": "command", "command": "<python>", "args": ["-c", "import os,runpy,sys;p=sys.argv[1];sys.argv=sys.argv[1:];os.path.isfile(p) and runpy.run_path(p,run_name='__main__')", "<script>", "hook"], "timeout": 15}]}],
     "StopFailure": [{"matcher": "rate_limit", "hooks": [{"type": "command", "command": "<python>", "args": ["-c", "import os,runpy,sys;p=sys.argv[1];sys.argv=sys.argv[1:];os.path.isfile(p) and runpy.run_path(p,run_name='__main__')", "<script>", "hit"], "timeout": 30}]}]
   }}
   ```

4. Check that the file still parses. In the terminal, also check that the old status line still shows and that `check` prints a number after the next reply. Tell the user where the backup is.
5. **To remove it**, take out the three hook entries and the copy step in the status line, then delete the skill folder.

Limits of the setup:

- The cutoff note was tested in unattended runs (`claude -p`) on Windows only. Whether it is also written in an open terminal session, in the desktop app, on macOS or on Linux is not tested, so do not promise it there. The handoff from "Save now" does not depend on it.
- The desktop app shows no status line, so the hook has no number there unless a terminal session of the same account is open. Use `get_usage` there.
- Claude Code reports these numbers only for paid claude.ai plans (or a gateway with a spend limit), and only after the first reply. It leaves out limits for a single model.
- After switching to another account, delete the `state` folder in this skill's folder.
- Everything the script saves stays in that folder: percentages, times, the session ID, folder and transcript paths, commit, branch and file names, and the tool's own limit message. It uses no network and reads no credential files.
