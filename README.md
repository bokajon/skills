# Agent skills by Jakob Christensen

38 free skills for people who run several coding agent sessions at once and want them to stay fast, apart and honest. Every skill comes from a problem I ran into in my own daily work with coding agents. More at https://jakobchristensen.com.

## Install

Each skill is its own plugin, so you install only the ones you want. Badge changes titles in Claude Code Desktop and in the Codex app. In other tools it can only suggest titles.

### Claude Code

```
/plugin marketplace add bokajon/skills
/plugin install <skill>@jakob-christensen
```

### Codex, Gemini CLI and Antigravity

These agents do not read this marketplace. Every skill folder under `plugins/<skill>/skills/<skill>/` is a plain skill folder with a `SKILL.md`. In Codex or Gemini CLI, copy the folder into `~/.agents/skills/`. In Antigravity, copy it into `~/.gemini/config/skills/`. Restart the app if the skill does not show up. Skills marked "for Claude Code Desktop" on https://jakobchristensen.com need that app's session tools and are not checked in Codex, Gemini CLI or Antigravity.

### Any other agent

```
npx skills@latest add bokajon/skills
```

The command lists the skills and lets you pick the ones to install for your agent.

## Skills by the problem they solve

### You start a work day and no longer know where everything stands

After a few days of parallel sessions it is hard to say which project is waiting on you, what was decided, or where that one question went. These skills give you the overview again and let you queue small tasks.

- [`morning-paper`](https://jakobchristensen.com/skills/morning-paper/) - After a break, shows where your work stands in one report
- [`cold-case`](https://jakobchristensen.com/skills/cold-case/) - Collects every question your sessions are waiting on into clickable boxes
- [`lost-and-found`](https://jakobchristensen.com/skills/lost-and-found/) - Finds the questions and ideas you once typed into a chat
- [`now-and-then`](https://jakobchristensen.com/skills/now-and-then/) - Remembers decisions and open points, so every session knows them
- [`jot`](https://jakobchristensen.com/skills/jot/) - Keeps a private diary and one log per project in plain Markdown files
- [`mission-brief`](https://jakobchristensen.com/skills/mission-brief/) - Collects small tasks and builds them together in one batch
- [`badge`](https://jakobchristensen.com/skills/badge/) - Marks chats by role and groups related ones

### Several agents work at once and get in each other's way

Parallel sessions can overwrite each other's work, a blocker can stall a run, and the wrong model can burn your budget on a simple job. These skills keep sessions apart and help when an agent is stuck or you are away.

- [`cheap-agents`](https://jakobchristensen.com/skills/cheap-agents/) - Decides if a helper agent is worth it, and which model is good enough
- [`lanes`](https://jakobchristensen.com/skills/lanes/) - Keeps agent sessions from overwriting each other's work in one repo
- [`bouncer`](https://jakobchristensen.com/skills/bouncer/) - Lets only one heavy job run at a time on your computer
- [`workaround`](https://jakobchristensen.com/skills/workaround/) - Finds another route when the direct one is blocked
- [`reroll`](https://jakobchristensen.com/skills/reroll/) - Asks again in a new chat that never saw the first answer
- [`lineup`](https://jakobchristensen.com/skills/lineup/) - Shows you truly different versions side by side, so you can pick one
- [`touch-grass`](https://jakobchristensen.com/skills/touch-grass/) - Works through your plan alone while you are away, then reports back
- [`egg-timer`](https://jakobchristensen.com/skills/egg-timer/) - Reminds you at the right minute and keeps your stop time

### You want to share something and need to know the claims hold up

Agents say that numbers are measured, that layouts fit and that nothing got lost, and they are often wrong. These skills check claims, media, prompts and private content before anything leaves your machine.

- [`nothing-lost`](https://jakobchristensen.com/skills/nothing-lost/) - Backs up before a big rewrite, then checks that no line got lost
- [`lie-detector`](https://jakobchristensen.com/skills/lie-detector/) - Makes your agent measure claims like “faster”, “smaller” or “unused”
- [`blindfold`](https://jakobchristensen.com/skills/blindfold/) - Blind-tests whether a changed prompt really is better
- [`measure-ui`](https://jakobchristensen.com/skills/measure-ui/) - Checks a web page with measured numbers instead of by eye
- [`pixel-edit`](https://jakobchristensen.com/skills/pixel-edit/) - Changes one detail in an image and keeps every other pixel
- [`media-review`](https://jakobchristensen.com/skills/media-review/) - Checks generated images, audio, video and 3D models against your brief
- [`recipe-book`](https://jakobchristensen.com/skills/recipe-book/) - Records how an approved result was made, so it can be repeated
- [`fingerprints`](https://jakobchristensen.com/skills/fingerprints/) - Checks a folder for names, paths and keys before you share it
- [`unrobot`](https://jakobchristensen.com/skills/unrobot/) - Makes a text read as if a person wrote it (WIP)

### You close a chat and are not sure the work is really finished

Forgotten commits, unpushed branches and half-done follow-ups hide behind a chat that looks complete. These skills check the state and hand the rest over to a fresh session.

- [`am-i-done`](https://jakobchristensen.com/skills/am-i-done/) - Checks whether the whole task is finished before you close the chat
- [`strays`](https://jakobchristensen.com/skills/strays/) - Finds commits you never pushed, and pushes them after your OK
- [`case-closed`](https://jakobchristensen.com/skills/case-closed/) - Marks completed chats automatically
- [`fresh`](https://jakobchristensen.com/skills/fresh/) - Spots when a session gets too long and hands the work to a fresh one
- [`last-call`](https://jakobchristensen.com/skills/last-call/) - Saves your work before the usage limit cuts it off
- [`safe-house`](https://jakobchristensen.com/skills/safe-house/) - Backs up your Git projects daily, including work in progress

### Old sessions, worktrees and files pile up and eat your disk

Every finished chat and every merged copy of a project stays behind until someone cleans up. These skills archive, remove and free space without touching work that is still open.

- [`cleanup-crew`](https://jakobchristensen.com/skills/cleanup-crew/) - Tidies up after agent work, asking all questions at once
- [`attic`](https://jakobchristensen.com/skills/attic/) - Archives verified completed chats
- [`tidy-sessions`](https://jakobchristensen.com/skills/tidy-sessions/) - Archives finished sessions in Claude Code Desktop, keeps the rest
- [`tidy-worktrees`](https://jakobchristensen.com/skills/tidy-worktrees/) - Removes merged worktrees and branches, keeps the rest
- [`sweep`](https://jakobchristensen.com/skills/sweep/) - Frees disk space on Windows drives, deletes only what you approve (WIP)

### You need game props or 3D models and have no artist to make, cut and check them

An AI generated model is usually one single mesh, and painting, modeling and cutting a batch of props by hand takes days. These skills build ten props from one word, cut a model into named parts with pivots, bake it into pixel sprites for a 2D game and check the result before you spend more on it.

- [`kiln`](https://jakobchristensen.com/skills/kiln/) - Creates a batch of 3D game props end to end
- [`chop-shop`](https://jakobchristensen.com/skills/chop-shop/) - Cuts a one-piece 3D model into parts that move
- [`sprite-shop`](https://jakobchristensen.com/skills/sprite-shop/) - Turns a 3D model's motion into pixel sprites

## Evidence

The Cases on https://jakobchristensen.com/#cases describe problems from my own sessions, with measured numbers and the rules that fixed them, for example how to reduce agent usage, how to keep parallel sessions stable and when to start a fresh chat.

## License

All skills are MIT licensed. This repo is generated from the skill files published on https://jakobchristensen.com, so please do not edit it by hand.
