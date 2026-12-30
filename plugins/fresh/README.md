# Fresh

Fresh ends a long or finished coding agent session cleanly. It writes a handoff file, suggests the model and effort for the next session, numbers the sessions of one task, and offers a new one. It also resumes work from a handoff file, or after a crash or stop, by checking the real state first and naming every difference. It was written for Claude Code and can also follow the same steps in other agent tools.

## How to use

In Claude Code 2.1.275 or later, this line installs the plugin:

```
/plugin install fresh --marketplace bokajon/skills
```

Type `/fresh` when you want to hand off. You can name the model for the next session, as in `/fresh opus`. Type `/fresh pause` to set up the next chat and leave it waiting for your message. To resume, paste the path of the handoff file into a new chat. The skill can also start by itself when its description matches, for example at a natural break in a very large session.

## Example

You have worked on a login bug for hours and the context is large. You type `/fresh`. The agent saves a handoff file with the goal, what is done, what is open, the file paths and the checks that must pass. It tells you the model and effort for the next session and offers to start it. In the new session you write "Read <path to the handoff file> and continue." The agent checks the branch and the uncommitted files, reports what changed, and goes on.

## What it runs

The plugin ships no hooks and no MCP server, and nothing runs when you install it. The skill is a set of instructions that the agent follows with your tool and your permission settings. Following them, the agent reads files, runs shell commands such as listing the saved file, and reads the git status, branch, worktrees and last commit. It looks at build logs and background jobs. When it resumes a handoff, it also runs the check commands listed there. If your tool offers these features, it can read and rename the session title, start a new session, and mark the previous session as finished. It starts a new session without asking only if you have agreed to that before, or in an away mode that you asked for.

## Optional hook in Claude Code

The skill can offer a hook that reminds the agent when the context is large or when you return after a long pause. Nothing is installed unless you say yes or ask for it. The hook needs Python. After your yes, the agent writes `context-checkpoint.py` into the skill folder from the code printed in `SKILL.md`, backs up your user-level `settings.json`, adds one `UserPromptSubmit` and one `PostToolUse` entry that run the script, and tests it. This applies to every project on your machine. The script reads the hook input, the session transcript and the optional `FRESH_CONTEXT_WINDOW` variable, and prints at most one note to the agent. It contains no network code and writes no files. The settings store the full path of the script, so check that path after a plugin update. To remove the hook, delete the two entries.

## What it sends and fetches

The skill contains no instruction to download anything or to send data to a web address, and the hook script makes no network requests. It collects no analytics. The handoff text becomes part of your conversation with your model provider, like anything else the agent writes. When it starts a new session through your tool, it passes on the first prompt, the goal and the handoff path.

## Files it writes

* A handoff file in the folder your instruction files name, or else in the session scratchpad or the system temp folder. The agent is told to remove keys, passwords and unneeded personal data first.
* A temporary lock file next to the handoff file, and a line in the handoff file that records which session took it over.
* An empty file named `.hook-declined` in the skill folder if you decline the hook.
* Only if you accept the hook: `context-checkpoint.py`, your user-level `settings.json` and a backup named `settings.json.bak-fresh`.

The work you resume can change other files, as the handoff describes it.

## Credits and license

Four rules for the handoff contents build on Matt Pocock's handoff skill from [mattpocock/skills](https://github.com/mattpocock/skills) (MIT license). Fresh is released under the MIT license. More at https://jakobchristensen.com/skills/fresh/.
