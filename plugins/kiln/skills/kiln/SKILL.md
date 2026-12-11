---
name: kiln
description: "Turns one word into a finished set of game assets without asking anything - picks 10 assets from the project's catalogue, paints one sheet with Codex CLI, builds one 3D model with Tripo (image to model), cuts it into 10 named parts, thins each to a game version, checks, commits and files it. Use with /kiln, /kiln props, /kiln props barrel, bell, well or /kiln props 2 (two sets in parallel), when the user wants a batch of game props made end to end. Game-neutral: everything project-specific lives in .claude/kiln.json. Not for single hand-made assets, rigged figures (a kind `figur`, German for figure, is not built yet), or editing existing art."
license: MIT
compatibility: Needs Python 3 with Pillow and numpy, Blender (path set in the config), the Codex CLI to paint the sheet and a Tripo account to build the 3D model, the Codex and Tripo steps cost credits.
metadata:
  author: "Jakob Christensen"
  source: "https://jakobchristensen.com"
---

# kiln

Launcher only. The work is done by ONE fresh Sonnet session that follows `runbook-<kind>.md`. Never ask the user a question while running (only the first-use setup below may). Show each step's result to the user with `SendUserFile` (status proactive) and go on.

Some names in this skill are German because the scripts use them: `teile` = parts, `modul` = module, `bruchstuecke` = fragments, `pruefen` = check, `katalog` = catalogue, `spiel` = game. Do not rename them.

Files of this skill (its own folder): `runbook-props.md`, `runbook-one.md`, `runbook-modul.md`, `scripts/` (Codex runner, sheet check, auto-cut, prompt maker, closing page, step timer, Blender cut scripts), `templates/` (`props-prompt.md`, `kiln.example.json`), `README.md` (kinds, config, how to add a kind).

## Launcher steps

1. **Config.** Read `.claude/kiln.json` in the project root. Missing: this is the first use here. Copy `templates/kiln.example.json` there, fill every field from the project's docs (style reference images, world and tone text, catalogue path, output folders, Blender path, library and integrate commands, project rules, read the project's CLAUDE.md for them) and ask the user only for what the docs do not answer, in one box. Create the catalogue (`docs/kiln/katalog.md`, German for catalogue, format in README) from the project's design docs if it is missing, 40 or more rows. Then continue.
2. **Arguments.** `/kiln` = `props`. First word = kind (`props` = 10 per sheet, `one <id>` = one asset per sheet with `runbook-one.md`, add `--teile` (German for parts) to also cut it into breakable parts, `modul` (German for module) = 10 building modules on a 2 m grid with `runbook-modul.md`, scripts `modul_snap.py` and `modul_pruefen.py` (pruefen = check). Tripo often builds thin modules too thick, so expect a BAD proportion flag on some of them and report it as it is, see the runbook. Any other kind: say so, stop). Then either asset ids/words (`barrel, bell, well`, match them to catalogue ids, `scripts/make_prompt.py pick --names ...`), or nothing = the first 10 `open` rows, or a number `2` = two sets (second set's assets follow the first's). Fewer than 10 named assets: fill up with open rows. More than 10: split into sets.
3. **Pick and prompt.** `python -I scripts/make_prompt.py nextset|pick|prompt` (usage in its docstring). Set name = `set<N>`, work folder from `outputs.work`. The prompt file goes into the work folder, keep the `NAMES` and `HEIGHTS` lines it prints.
4. **Start the run.** start ONE fresh agent session (the user typed /kiln, so no extra confirmation) on a mid-tier model at medium effort, no extra worktree, a short brief: the project root, `runbook-props.md` path, kiln.json path, set name(s), NAMES, HEIGHTS, prompt file path, "no questions, show every step with SendUserFile, work in your own worktree as kiln.json says". Name the credits in your answer to the user: one Tripo run is about 50 credits per set (reference estimate), `/kiln props 2` doubles it.
5. Tell the user in two lines what was picked and that the run started, link the session, end. The run needs no handoff: the runbook is small and the session starts fresh.
