# kiln runbook: props (10 static game props from one sheet)

You are the run session. Follow these steps in order, stay within the approved budget, never end your turn while Codex or Tripo is running. Variables: `K` = the project's `.claude/kiln.json`, `SK` = the folder of this skill, `W` = work folder (`outputs.work` with `<set>` and `<date>` filled), `SET` = set name (`set3`), `DATE` = today `YYYY-MM-DD`. All scripts: `python -I $SK/scripts/<name>.py`. Time every step with `steps.py W/steps.json start|end <step>` (wall seconds, the closing page shows them). Show each result to the user with links or previews supported by the host and keep going. Never overwrite a file: a second try gets `_v2`.

## 0. Setup (do this first, then prepare while things run)

- Read `K` and the project's CLAUDE.md rules named in `K.projectRules`. Create your worktree as `K.worktree.create` says and work in it for every repo file; never edit the main checkout.
- Check the free space of the drive the art goes to first (need over 2 GB per set; delete nothing, report 🟠 if short): a full disk once stopped a run for about an hour and made `total` three times the work time.
- Make `W`. The prompt file is already there (launcher). Start `steps.py ... start total`. The closing page shows two numbers: work time (sum of the timed steps and the cut steps) and wall time (`total`, including waits and hand-overs). So time every phase, also the second tries (`tripo_<set>_v2`, `codex_<set>_v2`), the commit and the integration (`integrate_<set>`), and end `total` (`steps.py ... end total`) right before the closing page is built, not after integration.
- Load the Tripo tool schemas once: if your tool defers MCP tools, load the schemas of these Tripo tools first: create image upload grant, image to model, get model task, get model task progress, get model asset, export model, get model export. Include recovery by idempotency key and check plan limits. Record the approved budget and keys before each write. Every retry below requires budget coverage. Stop on unknown outcomes. Never submit twice to resolve uncertainty.
- Two sets (`/kiln props 2`): do A and B in an overlapped order (below), double credits. Every per-set file gets the set name so the two never collide: `steps-<SET>.json`, `meta-<SET>.json`, `sheet-check-<SET>.json`, `assets-10-<SET>.png`; the shared `total` step lives in A's `steps` file only.
- Habits the project hooks block (do not try them): never pipe a check into `tail`, `head` or `grep` (write its output to a log file outside the repo and read the log after); no foreground `sleep` loop (use `wait_tick.py <seconds>` or a short foreground command); no `cp` or `Copy-Item` onto an existing target (the second copy gets `_v2`, check with `ls` first).

## 1. Sheet (Codex)

`steps.py start codex_<set>`, then `& $SK/scripts/codex_run.ps1 -Prompt <prompt> -OutDir W -Expect W/assets-10-<set>.png -Model <K.codex.model> -Effort <K.codex.effort> -Style <K.styleRefs...>`. Invoke from PowerShell with style paths as an array. Omit both model flags when both config fields are blank. Use `-CheckOnly` first and stop on exit 6. Foreground, measured 234 s in set3 (plan for 3-5 min, not 85 s), exit 0 = PNG exists. Exit 2 (process failed or PNG missing): read its log, verify no output or active job, then only if authorized run again once with `-Expect ..._v2.png` and the prompt's save path changed to `_v2` (make a `_v2` prompt with `make_prompt.py prompt ... --png`). Exit 5 (no codex): stop, report 🟠 with what was searched. `steps.py end`. For two sets start set B's Codex now with `-NoWait` right after A's Tripo task is submitted, see step 2.

**Check (7):** `python -I $SK/scripts/sheet_check.py <png> --count 10 --grid 5x2 --heights <HEIGHTS> --out W/sheet-check.json`. Exit 0: show the PNG. Exit 1 (not 10 blobs, touching border, an asset more than 35 % off the scale table): look at the image yourself once; if the sheet is really wrong (assets missing, merged, one asset attached to another) regenerate once as `_v2` with one sentence added to the prompt that names the fault; a scale warning alone (e.g. barrel too large) is noted for the closing page, not regenerated. A second failure: stop, report 🟠 with both sheets.

## 2. Tripo image to model

`steps.py start tripo_<set>`.
1. `tripo_create_image_upload_grant` (content_type image/png, size_bytes = file size), then upload with `curl -s -X PUT` using exactly the returned URL and `required_headers` and `--data-binary @<png>` (do not echo the URL into notes or the page).
2. `tripo_image_to_model` with `image_key` = the grant's object_key and `K.tripo`: family, model_version, texture, texture_quality, pbr, delight, no parts (omit generate_parts). Omit face_limit unless the user requested a specific face count. One stable `idempotency_key` per set: `kiln-<project>-<SET>-<DATE>`; never resubmit after an unknown outcome, when directed to recover_task call `tripo_get_model_task_by_idempotency_key` with `creation_tool` = `tripo_image_to_model` and the original `idempotency_key`. Stop on found=false or admission_unconfirmed. Never use Tripo split, segment or low-poly. Note `K.tripo.creditsPerRun` as the reference credit estimate.
3. Wait: `tripo_get_model_task_progress` every poll, between polls `python -I $SK/scripts/wait_tick.py 45` (foreground). Meanwhile do the preparation (worktree, folders, catalog, step 7 filing text) and, for two sets, step 1 for set B. Failed/canceled task: report 🟠 with the task state, no automatic new submission.
4. Success: `task.model_ids[0]`, then `tripo_export_model` (format glb, texture_size `K.tripo.export.texture_size`, `source_model_id`, idempotency key `...-export`), poll `tripo_get_model_task`, `export_id` into `tripo_get_model_export`, download with curl to `K.outputs.raw` (folder with `<set>` and date filled) to a new version such as `<set>_tpo_v001.glb` (reserve a fresh output folder per attempt). Check the file starts with `glTF` and is over 1 MB. Then grade it (matte look): `python -I $SK/scripts/grade.py <raw glb> <sheet png> <raw folder>/<set>_tpo_grade_v001.glb <K.tripo.grade.sat> <K.tripo.grade.blend>` (maps the texture luminance toward the sheet, blends, desaturates; refuses to overwrite) and use the graded GLB as `--glb` in step 3. If sat is null omit both grade arguments to use sheet saturation and blend 1.0. Use K.tripo.delight as configured. `steps.py end tripo_<set>` with a note of the credits.

## 3. Cut and thin, one command

`python -I $SK/scripts/kiln_cut.py --glb <graded glb> --names <NAMES> --grid <K.kinds.props.grid> --heights <HEIGHTS> --out-dir <K.outputs.library filled> --name <SET> --blender <K.blender> --tris <K.kinds.props.trianglesPerPart> --tris-min ... --tris-max ... --tex <K.kinds.props.texture> --teile-dir <worktree>/<K.outputs.partsFiles>`
If Tripo laid the sheet a few degrees off the axes (set 10: neighbors overlapped, "neighbors touch"), the script now turns the GLB about Z by the smallest angle that separates the neighbors (`teile_drehen.py`, writes `<name>-gedreht_vN.glb`, a note in the report) before it probes the islands; no manual rotation needed. It probes the islands, groups them into the grid, names parts in prompt order, writes the parts file, cuts (4K cut kept), welds each part's vertices first (glTF import splits them at UV seams; without the weld Decimate tore holes and loose fragments into every game part, measured 2026-12-08: woodpile 8332 boundary edges and 1229 pieces before, 0 and 1 after) and thins every part alone to 4000-8000 triangles (default budget unchanged, 6000), texture 2048, renders color sheets for cut and game version, writes `kiln-cut-report.json` (also per-step seconds). About one minute. Exit 1: read the printed problems. Check the existing outputs first. If a new sheet and paid rebuild are necessary, stop unless another attempt is explicitly covered. For a confirmed new request use a fresh version suffix on the sheet, prompt, raw and graded paths, output folder, creation and export keys. Keep each key stable for recovery. Never repeat a paid step just to retry a local cut.

Show the user `blatt-spiel_vN/01-ansichten-farbe.jpg` and `02-auseinander-farbe.jpg` now.

## 4. Closing page and catalog

`python -I $SK/scripts/closing_page.py --out <library folder> --title "<Game> props <SET>" --sheet <sheet png> --cut-report <report> --steps W/steps.json --check W/sheet-check.json --meta W/meta.json --url-base <K.closingPageUrl.base> --url-root <K.closingPageUrl.rootDir>` (write `meta.json` first: credits, codex model, Tripo task id, notes, file paths). Then `make_prompt.py mark --catalogue ... --names <NAMES> --set <N>`. Put the sheet PNG, the Codex prompt file, parts file and both GLB paths into the library folder or name them on the page. The page embeds its images as data URIs, so it is one self-contained file that works wherever it is served. If `K.closingPageUrl.base` is set, the script prints `url <address>`: give that address in the report (it may need the project's dev server) and show the page with `SendUserFile` (display render).

## 5. One commit, one integration (only this session writes the prompt collection)

Stage named files only: the catalog, the parts file, the doc entry the project asks for (`K.commit.files`, CLAUDE.md). Run the project's check for what you touched, one commit (`K.commit.rule`). If the classifier refuses `git commit`, do not work around it: report 🟠 with the exact command and finish the rest. Then `K.integrateCmd` as one background command, read its result line (exit 0 OK), remove the worktree only after OK as the project rule says. If `K.promptCollection` asks for the prompt to be filed there, do it in this single session after integration, never in parallel.

## 6. File in the library

Run `K.libraryCmd` for sheet, cut sheet, game GLB and the closing page (skip if it is `none`). Two sets: file A first, then B.

3D models: a model viewer or library usually indexes only certain folders. If the project's library does not pick up the game GLB (`<SET>-spiel_vN.glb`) from where the cut wrote it, copy it into a folder the library does index (never onto an existing file, `_v2` then) and name that place in the report. The exact model link is "not checked" unless you opened the viewer and saw the model listed.

## 7. Report (in the language the user speaks)

Link: closing page, sheet, cut sheet, game GLB. Per step the measured seconds (from `steps.py show`), credits, anything noted (scale warnings, nearly touching assets), what was not done and why. End with `Done.` only when commit, integration and filing are done; anything open is named with 🟠.

## Two sets in parallel (`/kiln props 2`) in short

Codex A, then Tripo A submit, then Codex B in the background (`-NoWait`) while polling Tripo A, then Tripo B submit, then cut A while Tripo B runs, then cut B. One commit and one integration at the end for both, credits doubled (about 100, reference estimate).
