---
name: sprite-shop
license: MIT
description: Render the animation clips of a 3D model (GLB or FBX, a Mixamo figure, a model from an auto-rigger or the node clips of chop-shop) in Blender as a pixel-art sprite sheet with a fixed palette, light steps, a 1 px outline and stepped motion, plus single frames, a lossless animated WebP and an atlas file for an engine. Use when a 3D character, vehicle or prop with clips must become 2D game sprites, when a 3D walk cycle should look hand-drawn, or when a pixel figure flickers from frame to frame. Not for modeling, rigging or making the clips (use an auto-rigger or chop-shop), not for photoreal renders, not for hand-painted pixel art.
compatibility: Needs Blender 4.4 or newer (free), Python 3 and the Pillow and numpy packages for the pixel step. Set SPRITE_SHOP_BLENDER to the Blender executable if the launcher does not find it.
metadata:
  author: "Jakob Christensen"
  source: "https://jakobchristensen.com"
---

# sprite-shop

Turn the clips of a 3D model into pixel sprites. Blender renders every step of every clip flat and unlit, a second pass carries the light, and a small Python step snaps both to one palette, adds the outline and builds the sheets. Because the palette is fixed across all clips, the figure keeps its colors from walk to hit to idle.

Everything runs through one launcher: `python -I scripts/bake.py <command> ...` (paths relative to this skill's folder). It starts Blender with `-b --factory-startup --python-exit-code 1`. Stop on a nonzero exit, even if a partial output exists. Run `python -I scripts/bake.py where` first: it prints the Blender it will use, or says there is none.

Every output goes into a new folder. The scripts refuse to write into a folder that has files in it, so the source model, the raw passes and every earlier bake stay as they are.

## Steps

1. **Look at the clips.** `python -I scripts/bake.py clips <model>` lists every clip with seconds and frame count at the chosen rate. A file without clips cannot be baked: say so and point to an auto-rigger or chop-shop.
2. **Find the facing.** Bake one short clip twice, `--azimuth 90` and `--azimuth -90` (`bake <model> <new-folder> --clips <clip> --azimuth 90`), and open `pixel/<clip>_sheet.png`. Models are built facing different ways, so keep the azimuth where the figure faces the direction the game needs. Done when `frame_00.png` shows the figure facing that way.
3. **Fit the cell.** `--size 64` is a square cell, `--size 96x64` a wide one. The figure fills the cell from the feet up, so a wide model needs a wide cell, or it shrinks to a dot. Done when the figure fills most of the height in `frame_00.png`. One frame is fitted around every pose of every clip, which keeps the scale equal from clip to clip. Clips that travel across the screen shrink the figure, so move the figure in place.
4. **Bake everything in one run.** `python -I scripts/bake.py bake <model> <new-folder> --size 96x64 --azimuth -90 --palette 24`. Pick `--palette` as the most colors the whole project may use, outline included. Add `--include-end` for clips that do not loop (hit, death), because a loop closes without its last pose. Read `pixel/report.json`: `colours_used` is at most `colours_available`.
5. **Look at the result.** Open each `<clip>_sheet.png` and one `<clip>.webp`. Judge the light, the outline and the motion, then name what looks wrong in one line before changing a number.
6. **Calm the flicker.** Two pixels that swap color from step to step read as flicker, most of all in the face. `report.json` gives `flicker_top_before_percent`. Re-run only the pixel step (the raw passes are kept): `python -I scripts/bake.py pixel <folder>/passes <new-folder> --palette 24 --hold-top N`, where N is the number of rows from the crown to the chin. That head is taken from the first frame and only moved by whole pixels. Compare `flicker_top_after_percent` and the WebP. Frozen means 0 percent, and a frozen head looks stiff, so try a smaller N first. Each frame lists its `hold_match`. A clip where the head turns (look around) matches badly: leave it out of the hold, or lower `--hold-min`, instead of forcing it.
7. **Tune the look**, each in a new pixel run:
   - `--steps 2` for a flatter look, `--steps 1` for flat colors, `--light-cuts 0.4,0.75` to fix where the light steps begin (default: equal thirds of the lit pixels).
   - `--samples 8` at the render step for calmer edges (every pixel is the majority of SS x SS samples). `--samples 1` makes a fast, rough preview.
   - `--outline none` or another color, `--no-clean` to keep single stray pixels.
8. **Measure.** Check the sheets with `/media-review` when it is installed: `python -I <media-review>/scripts/check_image.py pixel/*_sheet.png --max-colors <palette> --transparent`. Without it, `report.json` carries the color count. Colors and transparency are measured. Whether the animation reads well is the user's call: show the WebP and say so.
9. **Hand over.** The sheets, `<clip>/frame_NN.png`, `<clip>.webp`, `atlas.json` (cell size, rate, frame rectangles) and `palette.json`.

## More directions or clips later

Run the next bake with `--palette-file <first-run>/pixel/palette.json`: the colors stay the same. One bake per direction, same `--size`. The fit is computed per run, so check that the figure has the same height in each direction.

## Inputs

- **Node clips without a skeleton** (the output of chop-shop): works as is.
- **Skinned figures** (Mixamo, auto-rigger output): clips are the animations Blender finds in the file. A Mixamo-rigged GLB and an FBX exported by Blender were tested. A fresh Mixamo FBX download was not, so say "not checked" for it until a run works. An FBX names its clips like `Armature|Armature|02-walk`: pass that name in quotes to `--clips`.
- Colors come from the base color texture of the materials (`--colour-source material` takes the material color). Shadows, transparency and emission are not rendered.

## Limits

One flat render: no cast shadows, no glow, no particles. The light is a fixed studio light in front of the camera and does not move with the figure. Only `.glb`, `.gltf` and `.fbx` are read.
