# Agent skills by Jakob Christensen

This repo is a Claude Code plugin marketplace with 27 free skills for coding agents. Each skill is its own plugin, so you install only the ones you want. The repo is generated from the skill files published on https://jakobchristensen.com, so please do not edit it by hand.

## Install

Add the marketplace once:

```
/plugin marketplace add bokajon/skills
```

Then install a skill by name:

```
/plugin install <skill>@jakob-christensen
```

## Install in Codex

Codex does not read this marketplace. Every skill folder under `plugins/<skill>/skills/<skill>/` is a plain skill folder with a `SKILL.md`, so copy the folder into `~/.agents/skills/` (the Codex documentation names `$HOME/.agents/skills` for personal skills) and restart Codex if the skill does not show up. Skills marked "for Claude Code Desktop" on https://jakobchristensen.com need that app's session tools and are not checked in Codex.

## Skills

| Skill | What it does |
| --- | --- |
| `am-i-done` | Checks whether the whole task is finished before you close the chat |
| `attic` | Archives sessions that have a ✓ check mark in Claude Code Desktop |
| `blindfold` | Blind-tests whether a changed prompt really is better |
| `cheap-agents` | Decides if a helper agent is worth it, and which model is good enough |
| `chop-shop` | Cuts a one-piece 3D model into parts that move |
| `cleanup-crew` | Tidies up after agent work, asking all questions at once |
| `cold-case` | Collects every question your sessions are waiting on into clickable boxes |
| `fingerprints` | Checks a folder for names, paths and keys before you share it |
| `fresh` | Spots when a session gets too long and hands the work to a fresh one |
| `lanes` | Keeps agent sessions from overwriting each other's work in one repo |
| `lie-detector` | Makes your agent measure claims like faster, smaller or unused |
| `lost-and-found` | Finds the questions and ideas you once typed into a chat |
| `measure-ui` | Checks a web page with measured numbers instead of by eye |
| `media-review` | Checks generated images, audio and video against your brief |
| `mission-brief` | Collects small tasks and builds them together in one batch |
| `morning-paper` | After a break, shows where your work stands in one report |
| `nothing-lost` | Backs up before a big rewrite, then checks that no line got lost |
| `now-and-then` | Remembers decisions and open points, so every session knows them |
| `reroll` | Asks again in a new chat that never saw the first answer |
| `stamped` | Puts a ✓ check mark on finished sessions in Claude Code Desktop |
| `strays` | Finds commits you never pushed, and pushes them after your OK |
| `sweep` | Frees disk space on Windows drives, deletes only what you approve |
| `tidy-sessions` | Archives finished sessions in Claude Code Desktop, keeps the rest |
| `tidy-worktrees` | Removes merged worktrees and branches, keeps the rest |
| `touch-grass` | Works through your plan alone while you are away, then reports back |
| `unrobot` | Makes a text read as if a person wrote it (WIP) |
| `workaround` | Finds another route when the direct one is blocked |

More about each skill, with examples, is on https://jakobchristensen.com.

## License

All skills are MIT licensed.
