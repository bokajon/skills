---
name: touch-grass
license: MIT
description: Away mode for an existing plan. The agent makes reversible decisions, logs how to undo them and reports what still needs the user. Use when the user requests /touch-grass or explicitly asks the agent to finish the plan on their behalf while they are away. Start directly in those cases. If the user only announces an extended absence with work still open, offer Touch Grass once without interrupting normal work. Only an explicit yes activates the offer. Not for brief breaks, a discussion of the skill, or an empty plan.
metadata:
  compatibility: Needs an agent that can run shell commands, read the system clock and write files outside the repository. Uses git where the project is a git repository. Keep-awake, push notification and the fresh-session checkpoint use tools that only some apps offer (for example the Claude Code desktop app). Where a tool is missing the skill says so and carries on.
  author: "Jakob Christensen"
  source: "https://jakobchristensen.com"
---

# Touch grass

## Before starting

Check the user's intent before doing anything in sections 1 to 7. Only consider an existing plan with unfinished work the user requested. A short break ("brb"), a quoted example, a discussion of this skill, a request to pause, or an empty plan needs no offer. Respect any instruction to stop.

- **Direct request.** Start immediately for a deliberate invocation such as `/touch-grass` or an explicit instruction like "Finish the plan without me and decide for me." Resume an already active away-mode handoff without asking again.
- **Absence alone.** If the user simply says they will be away for a while, offer the choice once per absence. Use a nonblocking question box in the user's language. If a box would pause work or is unavailable, use one short message with the same choices. Start directly with the question, without a heading. Use the following wording in English. In other languages, translate the question, explanation and both choices naturally into the user's language. Keep the name Touch Grass and the limits on what you can decide. If the box only supports plain text, omit the bold markers.

> Should I use the **Touch Grass** skill to work through the rest of your plan and make reversible decisions for you until you return?
>
> I'll record each decision and how to undo it. Anything that needs your approval will wait for you.

Choices: “Yes, make provisional decisions for me” / “Keep working as usual”.

**While the offer is open**, keep working under the existing instructions. Silence, a default selection, a decline or an unrelated reply leaves normal mode in place. Do not start a log, enable keep-awake or mark a handoff as away while waiting. For this offer, start section 1 only after an explicit yes while the plan is still open. That yes starts the run and does not count as a return in section 7. If you hand off the work, note that the offer was already made and normal rules still apply. Drop the offer when the user returns or the plan ends. No choice grants extra permissions.

## 1. Start after activation

1. **Plan.** Write the steps from the conversation (task list, spec, brief) as a task list. Take only work the user asked for, never an idea that was only discussed. If there is none, say so in one line and stop. Invent nothing.
   Then check the repository: is it a git repository, which uncommitted changes exist (note them in the log, they are the user's and are never staged or committed), and which command is the project's full check (none: log "no automated check").
2. **Keep the machine awake.** If a keep-awake tool exists (load it first if it is deferred), call it so the machine stays on until the session is idle. It may need the user's one-time approval, so call it right after the plan exists, before the first step. Where no such tool exists, say the machine is not kept awake.
3. **Log file.** Create a log file in a temporary folder outside the repository, named `touch-grass-<project>-<date>-<time>.md`, with a header (project, start time, the plan, the line "away mode on"). Take the start time and every later time from the system clock (run a date command), never from memory or a guess. Never write secrets, tokens, passwords or .env values into the log, a handoff, a notification or an agent brief, and never stage or commit .env or credential files.
4. **Announce** briefly, in the language the user uses: what comes up, where you already expect something to wait for the user, and whether the app's permission mode would still stop the run at a prompt (then say so, so the user can change it before leaving). Then start at once. Do not wait for an answer.

## 2. Decide instead of asking

A question that would be a box or a prompt (also every question the user's own instructions ask for) is not asked. An approval that the user's instructions or the app's permission rules require for an action (push, deleting, publishing, a permission prompt) is no such question and stays a skip under section 3. First look the answer up in the conversation and the project's own files. Log a decision only when a real choice remains. Take your recommendation, build it as its own commit (stage only the files of this decision) so it can be reverted alone. Outside a git repository record the changed file paths and the manual undo steps instead of a commit, and in the same moment append one entry to the log: number, question, options, choice, reason in one sentence, commit, how to undo. Make reversible choices about implementation, order and taste within the user's plan. These decisions are provisional. Keep requirements and approval boundaries intact. A plain step that raised no question is not an entry: the task list shows it.

Color each entry when you write it: 🟢 easy to undo and nothing builds on it. 🟡 later steps build on it. Before you start a step, check the log: if it uses the result of a 🟢 entry, change that entry to 🟡 first. Before the report, check every 🟢 entry once more against the later steps.

**Never stop the chat to wait or ask while away.** A turn does not end on a question, a box or `blocked: true` before the final report (section 6). A step that waits on something that resolves on its own (another session's unmerged branch, a running check or integration) is neither a skip nor a question: take the recommendation (go ahead, name the risk and the overlap in the message to the other session, leave the other session's work untouched), log it as an entry, and carry on. Also never end a turn with "I will start it once X is done" and no action: do the step now, or if it truly cannot run yet, start one background wait that wakes the session.

## 3. Skip, never decide

Skip a step, and every step that depends on it, only when it is one of these:

- Not reversible or reaching outside: deleting data that is not in a git commit or another restorable backup, deleting anything remote, publishing, push, messages, renaming something public, changes outside the project folder (other than the log and handoff files), migrations against remote or shared databases, credentials and access settings.
- Deploy, unless the project's own instructions name it as allowed while the user is away (a line such as "also when the user is away" or "also in touch-grass", and a plain "deploy without asking" is not enough). Even then only if all three hold: the full check is green, the log holds the exact command that undoes the deploy, and a check after the deploy confirms the live result (the project's own way, for example comparing a file's hash, none known: skip). Log it as a 🟡 entry with how to undo it.
- Costs money.
- Needs a more expensive model than the user's rules allow, or more agents or sessions at once than they allow (with no such rules: more than two).
- Needs the user's eyes, ears or hands: signing in, a step known to need a permission prompt, a refused command (never retried in another form).
- Is another session's work (not a session you started yourself: those belong to your plan, see section 5).

Log it as 🟠 with the step's name, the dependent steps skipped, and the exact link or command the user needs. Then continue with everything independent. If nothing independent is left, go straight to section 6. Anything outside this list you decide yourself, as long as it stays local to the project and changes no requirement, security setting, cost or outside system.

## 4. Delegate

Follow the user's model rules. With none, give each agent the cheapest model that does its job, and run at most two at once. Each brief is written for a fresh context window (some tools fork the whole conversation by default) and states: commit the finished part and report what is open. Start no session of your own. Do not publish, deploy, rename or integrate. Do not write to the log file: return each decision in the entry fields of section 2, and the parent numbers and appends them.

**Context checkpoint.** When the app shows the context size and it passes half the window, or after the context was compacted once, write a handoff file outside the repository with the log path, "away mode on" and the line "obey sections 3 and 5 of touch-grass: skip list, no secrets, no push" in it. Then, where the app can start a fresh session for you, start one with the handoff as its brief and end your turn. That session writes the report below and you show it when its note arrives. If the app refuses or only shows a card, do not wait for a click: keep working here, since the context is compacted automatically and the log file carries the state. Without a context figure, start no fresh session.

## 5. Keep going

You are done only when every item is done, skipped or failed. A step whose command exits non-zero, or whose stated result is not reached, has failed, even if you saved the output or can explain the error. A failure that the user's eyes or hands would not fix (a dead service, a missing dependency) is such a failure, not a skip. It gets at most three attempts, each a different approach (another fix, another tool, another dependency), never the same command again. Then log it as 🔴 with what was tried, skip the steps that need its result, and go on with the independent ones (never 🟢). After each checked step, commit locally and integrate as the project's Git rules say (integrating means only what those rules call it, usually a local merge into the default branch. Never a push or a pull request), so an abort by a usage limit costs nothing and "continue" resumes from the log file and the Git state. A permission prompt stops the session and cannot be avoided: the log shows where it stopped.

**Sessions you started.** A session you started, and any session it started in turn (named in its report), belongs to your plan until it is done. A note that it "finished a turn" only means that turn ended, not that the work is done. Before you end a turn, list your linked sessions (in the Claude desktop app: `list_sessions` with `"linked": true`), read the latest events of each one that still runs or reported open parts, and follow up with a message or do the part yourself. Leave only when none runs and every report holds nothing but 🟠 items. While one still runs and you must end the turn to be woken, first schedule a recurring wake-up about every 20 minutes where the app has one (Claude desktop app: `CronCreate`) with the prompt "check the linked sessions and continue the plan", so a lost note cannot stall the run, and delete it (`CronDelete`) only when all are done and the final report is written. Pausing or stopping the build does not delete it.

## 6. Finish

1. Run the project's full check once and write its result into the log.
2. Send a notification where a notification tool exists.
3. If the `case-closed` skill is installed, seal the session once the report is final and nothing waits for the user (otherwise put `✓ ` at the start of the session title). Start with the plain steps done, from the task list in one line, then build the report of decisions from the log file only, never from memory, in this order, one numbered line per entry, color first, each with its logged details (🟡 and 🟢: question, choice, reason, commit), so "undo number 3" works without a question:
   - 🟠 skipped, I need you (decision or action, with link or exact command). **Every 🟠 line also carries the clickable link to the chat that holds the open point** (in the Claude desktop app `[session title](#local_<id>)` with the id from the session list), so the user opens it with one click. A 🟠 line without that link is not finished. Where an open point belongs to no chat, say "no chat" instead of leaving the link out silently.
   - 🔴 failed (what was tried)
   - 🟡 decided by me, other things build on it (look at these first, changing costs rework)
   - 🟢 decided by me, easy to undo
4. Then ask each 🟠 decision as a question the user can answer in one click or line, with the same chat link in the question.
5. If something stopped the run early (a permission prompt, a usage limit), say where it stopped.

## 7. End

Away mode ends with the report, or as soon as the user writes again. If the user writes mid-run, start no new work, finish the action in progress, show the report of the log so far, and ask questions normally again.
