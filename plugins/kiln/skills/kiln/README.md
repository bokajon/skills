# kiln

One word in, a finished set of game assets out. `/kiln props` picks 10 props from the project's catalog, paints one sheet with Codex CLI, builds one 3D model from it with Tripo (image to model, via the Tripo MCP), cuts that model into 10 named, pivoted parts, thins each part to a game version, checks every step, commits once, integrates once and files the result. It asks nothing while it runs and shows each step's result.

## Folder

| File | Purpose |
|---|---|
| `SKILL.md` | the launcher: reads the config, picks the assets, writes the prompt, selects the runbook and one authorized owner |
| `runbook-one.md` | kind `one`: one asset per sheet, full 4K texture, game version by `one_thin.py`, optional `--teile` (German for parts, chop-shop procedure) |
| `runbook-modul.md` | kind `modul` (German for module): 10 building modules on a 2 m grid, `modul_snap.py` (size, pivot, edges), `modul_pruefen.py` (pruefen = check, check page G), `bruchstuecke.py` (German for fragments) splits a closed module into fragments |
| `runbook-props.md` | what that session follows (kind `props`), later kinds get their own `runbook-<kind>.md` |
| `templates/props-prompt.md` | the Codex prompt with `{{PLACEHOLDERS}}` (shared scale with invisible yardstick, each asset stands alone, 5 x 2 grid) |
| `templates/kiln.example.json` | the per-project config to copy to `.claude/kiln.json` |
| `scripts/codex_run.ps1` | finds `codex.exe` (PATH, npm global, else the Store app folder copied with its four helper exes), runs `codex exec`, waits until the PNG exists |
| `scripts/make_prompt.py` | catalog helper: `nextset`, `pick`, `prompt`, `mark` |
| `scripts/sheet_check.py` | counts the objects on the sheet (must be 10 on the dark background), border touches, scale against the height table |
| `scripts/kiln_islands.py`, `kiln_cut.py` | island probe, grouping into the grid, parts file, cut, thinning, preview sheets, in one command |
| `scripts/teile_*.py` | the generic Blender cut, thin and preview scripts (copies of the proven ones) |
| `scripts/closing_page.py`, `steps.py`, `wait_tick.py` | closing page, step timer, wait between polls |

## Config `.claude/kiln.json` (per project)

`game`, `styleRefs` (absolute paths of 1-2 style images), `styleText`, `world`, `tone`, `view`, `yardstick`, `catalogue`, `worktree.create`, `outputs` (`work`, `raw`, `library`, `partsFiles`, `<set>` and `<date>` are filled in), `blender`, `codex` (`model`, `effort`), `tripo` (proven settings: HD v3.5, texture detailed 4K, pbr false, delight false, automatic sizing unless a face count is requested, optional grade.sat and grade.blend, no parts, export GLB 4096), `kinds.props` (`grid`, triangle range, texture size), `kinds.one`, `kinds.modul`, `libraryCmd`, `commit`, `integrateCmd`, `promptCollection`, `projectRules`. If the file is missing the launcher creates it from the example on first use.

## Catalog (path in the config)

A markdown table `| id | name | status | height_m | length_m | look | rests on |`. `status` is `open` or `set N`. `height_m` feeds the prompt's scale table and the checks. For props the launcher takes the first 10 `open` rows or the named ones, the run marks them `set N`.

## Requirements

Codex CLI (or the Codex Store app), the Tripo MCP server connected, Blender 4.4+ (`blender` path in the config), Python 3 with Pillow and numpy.

## Checks the run makes

Sheet: exactly 10 blobs on the background, none on the image border, drawn heights within 35 % of the shared scale. Cut: 10 non-empty groups, no touching neighbors, part heights match the table order (mirror orientations are tried). Game version: every part 4000-8000 triangles (or its own size when smaller), texture 2048, the 4K cut is kept. A failed check regenerates the sheet once as `_v2`.

## Add a kind

`figur` (figure), `gebaeude` (building), `environment` later: add `runbook-<kind>.md` (props = cut and decimate, figures also rig, buildings one per image), `templates/<kind>-prompt.md`, a `kinds.<kind>` block in the config, the common steps (config, catalog, Codex, Tripo, checks, commit, filing, closing page) stay the same.

## Credits and cost

One Tripo run per set, about 50 credits in the Studio UI (reference estimate, API charge not checked). `/kiln props 2` runs two sets overlapped and doubles it. Leave both CLI fields empty to inherit settings, or verify the pair against `codex debug models`. Check actual prices and authorized retries before submission.

## Measured (reference project, 2026-12-08)

Auto-cut on the set 2 model (843 710 triangles, 702 loose islands): islands 15.8 s, 4K cut 24.6 s, thinning 10.5 s, both preview sheets 7.9 s, whole command 59 s, the grouping reproduced the hand-made set 2 order and 10 non-empty parts with 6000 triangles each. Sheet check on the set 2 sheet: 10 blobs, and it flags the oil barrel (1.55 x) and milk can (1.59 x) as drawn too large, which is what set 2 showed.

## Added 2026-12-08

`kiln_cut.py --rebake` (per-part texture, optional, no measured sharpness gain in the reference project), `texel_mess.py`, `vergleich_render.py`, `ansicht_render.py` (measure and compare), `one_prompt.py`, `one_thin.py`, `templates/one-prompt.md` (kind `one`). Kind `modul` and break pieces: see `runbook-modul.md` and `runbook-one.md`.
