# Agent skills by Jakob Christensen

29 free skills for people who run several coding agent sessions at once and want them to stay fast, apart and honest. Every skill comes from a problem I ran into in my own daily work with coding agents. More at https://jakobchristensen.com.

## Install

Each skill is its own plugin, so you install only the ones you want.

### Claude Code

```
/plugin marketplace add bokajon/skills
/plugin install <skill>@jakob-christensen
```

### Codex

Codex does not read this marketplace. Every skill folder under `plugins/<skill>/skills/<skill>/` is a plain skill folder with a `SKILL.md`, so copy the folder into `~/.agents/skills/` (the Codex documentation names `$HOME/.agents/skills` for personal skills) and restart Codex if the skill does not show up. Skills marked "for Claude Code Desktop" on https://jakobchristensen.com need that app's session tools and are not checked in Codex.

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
- [`now-and-then`](https://jakobchristensen.com/skills/now-and-then/) - Remembers decisions and open points, so every session knows them
- [`lost-and-found`](https://jakobchristensen.com/skills/lost-and-found/) - Finds the questions and ideas you once typed into a chat
- [`mission-brief`](https://jakobchristensen.com/skills/mission-brief/) - Collects small tasks and builds them together in one batch

### Several agents work at once and get in each other's way

Parallel sessions can overwrite each other's work, a blocker can stall a run, and the wrong model can burn your budget on a simple job. These skills keep sessions apart and help when an agent is stuck or you are away.

- [`cheap-agents`](https://jakobchristensen.com/skills/cheap-agents/) - Decides if a helper agent is worth it, and which model is good enough
- [`lanes`](https://jakobchristensen.com/skills/lanes/) - Keeps agent sessions from overwriting each other's work in one repo
- [`workaround`](https://jakobchristensen.com/skills/workaround/) - Finds another route when the direct one is blocked
- [`reroll`](https://jakobchristensen.com/skills/reroll/) - Asks again in a new chat that never saw the first answer
- [`touch-grass`](https://jakobchristensen.com/skills/touch-grass/) - Works through your plan alone while you are away, then reports back

### You want to share something and need to know the claims hold up

Agents say that numbers are measured, that layouts fit and that nothing got lost, and they are often wrong. These skills check claims, media, prompts and private content before anything leaves your machine.

- [`lie-detector`](https://jakobchristensen.com/skills/lie-detector/) - Makes your agent measure claims like faster, smaller or unused
- [`measure-ui`](https://jakobchristensen.com/skills/measure-ui/) - Checks a web page with measured numbers instead of by eye
- [`media-review`](https://jakobchristensen.com/skills/media-review/) - Checks generated images, audio, video and 3D models against your brief
- [`blindfold`](https://jakobchristensen.com/skills/blindfold/) - Blind-tests whether a changed prompt really is better
- [`nothing-lost`](https://jakobchristensen.com/skills/nothing-lost/) - Backs up before a big rewrite, then checks that no line got lost
- [`fingerprints`](https://jakobchristensen.com/skills/fingerprints/) - Checks a folder for names, paths and keys before you share it
- [`unrobot`](https://jakobchristensen.com/skills/unrobot/) - Makes a text read as if a person wrote it (WIP)

### You close a chat and are not sure the work is really finished

Forgotten commits, unpushed branches and half-done follow-ups hide behind a chat that looks complete. These skills check the state and hand the rest over to a fresh session.

- [`am-i-done`](https://jakobchristensen.com/skills/am-i-done/) - Checks whether the whole task is finished before you close the chat
- [`strays`](https://jakobchristensen.com/skills/strays/) - Finds commits you never pushed, and pushes them after your OK
- [`stamped`](https://jakobchristensen.com/skills/stamped/) - Puts a ✓ check mark on finished sessions in Claude Code Desktop
- [`fresh`](https://jakobchristensen.com/skills/fresh/) - Spots when a session gets too long and hands the work to a fresh one

### Old sessions, worktrees and files pile up and eat your disk

Every finished chat and every merged copy of a project stays behind until someone cleans up. These skills archive, remove and free space without touching work that is still open.

- [`cleanup-crew`](https://jakobchristensen.com/skills/cleanup-crew/) - Tidies up after agent work, asking all questions at once
- [`attic`](https://jakobchristensen.com/skills/attic/) - Archives sessions that have a ✓ check mark in Claude Code Desktop
- [`tidy-sessions`](https://jakobchristensen.com/skills/tidy-sessions/) - Archives finished sessions in Claude Code Desktop, keeps the rest
- [`tidy-worktrees`](https://jakobchristensen.com/skills/tidy-worktrees/) - Removes merged worktrees and branches, keeps the rest
- [`sweep`](https://jakobchristensen.com/skills/sweep/) - Frees disk space on Windows drives, deletes only what you approve

### You have a 3D model from a generator and need it split into parts, turned into sprites or checked

An AI generated model is usually one single mesh. These skills cut it into named parts with pivots, bake it into pixel sprites for a 2D game and check the result before you spend more on it.

- [`chop-shop`](https://jakobchristensen.com/skills/chop-shop/) - Cuts a one-piece 3D model into parts that move
- [`sprite-shop`](https://jakobchristensen.com/skills/sprite-shop/) - Turns a 3D model's motion into pixel sprites

### You need a batch of game props and have no artist for them

Painting, modelling, cutting and thinning each prop by hand takes days. This skill runs the whole chain for ten props at a time.

- [`kiln`](https://jakobchristensen.com/skills/kiln/) - Builds a batch of game props end to end

## Evidence

The Case Files on https://jakobchristensen.com/#cases describe problems from my own sessions, with measured numbers and the rules that fixed them, for example how to reduce agent usage, how to keep parallel sessions stable and when to start a fresh chat.

## License

All skills are MIT licensed. This repo is generated from the skill files published on https://jakobchristensen.com, so please do not edit it by hand.
