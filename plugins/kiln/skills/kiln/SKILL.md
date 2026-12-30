---
name: kiln
description: "Build static game assets from a project catalog, a Codex sheet and Tripo. Use /kiln or /kiln props for ten named parts, /kiln props barrel, bell, well for a selection, /kiln props 2 for two sets, /kiln one <id> for one asset with optional --teile, or /kiln modul for ten grid modules. Includes thinning, checks, integration and filing under the project rules. Not for rigged figures or editing existing art."
license: MIT
compatibility: Needs Python 3 with Pillow and numpy, Blender 4.4+ (path set in the config), the Codex CLI to paint the sheet and a Tripo account to build the 3D model, the Codex and Tripo steps cost credits.
metadata:
  author: "Jakob Christensen"
  source: "https://jakobchristensen.com"
---

# kiln

Use one owner for the selected runbook. If authorized and supported, start one fresh session with an available project-approved model and supported effort (prefer medium when appropriate). Otherwise run here. Show results using the host's available file links or previews. Verify permissions, budget, current provider settings and Blender version before any paid work. Stop for missing approval. Never infer permission for another paid attempt from a failed check.

Some names in this skill are German because the scripts use them: `teile` = parts, `modul` = module, `bruchstuecke` = fragments, `pruefen` = check, `katalog` = catalog, `spiel` = game. Do not rename them.

Files of this skill (its own folder): `runbook-props.md`, `runbook-one.md`, `runbook-modul.md`, `scripts/` (Codex runner, sheet check, auto-cut, prompt maker, closing page, step timer, Blender cut scripts), `templates/` (`props-prompt.md`, `one-prompt.md`, `kiln.example.json`), `README.md` (kinds, config, how to add a kind).

## Launcher steps

1. **Config.** Read `.claude/kiln.json` in the project root. Missing: this is the first use here. Copy `templates/kiln.example.json` there, fill every field from the project's docs (style reference images, world and tone text, catalog path, output folders, Blender path, library and integrate commands, project rules, read the project's CLAUDE.md for them) and ask the user only for what the docs do not answer, in one box. For props, create a missing catalog (`docs/kiln/katalog.md`, format in README) from the design docs. For one or modul, follow only that runbook’s input requirements. Then continue.
2. **Route by command.** Read the matching runbook before selecting assets. Reject unknown kinds.
   - `/kiln` or `/kiln props`: use `runbook-props.md` and `make_prompt.py nextset|pick|prompt`. Pick ten open rows, fill named selections with open rows, split larger lists into sets. For `props 2` use two disjoint sets. Keep NAMES and HEIGHTS.
   - `/kiln one <id> [--teile]`: use `runbook-one.md` and `one_prompt.py` for exactly that ID. No grid, extra rows or batch cut. Only split on request.
   - `/kiln modul`: use `runbook-modul.md` with the ten raster keys in order, front views and the snap and seam checks. No filling with props.
3. **Preflight.** For the sheet runner leave both Codex fields empty to inherit CLI settings or select a visible slug and supported effort from `codex debug models`. Run the sheet command with `-CheckOnly` first. Check each generation and export against the authorized credit budget, including any retries. Use distinct versioned paths. A missing file or timeout is not proof of failure.
4. **Run.** Pass the project root, selected runbook, config, worktree plan, IDs, dimensions, prompt paths and budget to the owner. Report the selection and actual start, link any session and verify its results. Do not start a second owner.
