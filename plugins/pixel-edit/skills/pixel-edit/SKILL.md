---
name: pixel-edit
license: MIT
description: Edit a specific detail of an existing still image while preserving every pixel outside a preselected mask. Use automatically for local changes, removals, additions and retouches, including short follow-ups such as "change the buttons", "remove that speck" or "make its eyes blue". The user need not mention a mask or pixel preservation. Exclude new images, full redesigns, global restyling, resizing and review alone.
metadata:
  author: "Jakob Christensen"
  source: "https://jakobchristensen.com"
---

# Pixel Edit

Treat the latest accepted full-resolution image as the base unless the user
selects another version. Earlier references guide appearance only. Preserve
the base and save a new version. Never edit a scaled preview as the master.

1. Inspect the base. Identify the requested detail and protect adjacent features,
   including holes and gaps. Infer a tight mask yourself when the target is
   clear. If two targets fit, ask the user which one to change.
   For a move, include the old and new footprints. Include only necessary
   edge pixels and contact shadows. Prefer several small islands over a large
   rectangle. Keep unrelated details inside the outline black.
2. Before producing any edit, save and inspect a same-size 8-bit grayscale
   PNG mask (Pillow mode L). Black protects, white replaces, gray blends.
   **Every nonzero pixel is editable.** Keep feathering inside the boundary.
   Inspect the mask against the base at native size and zoom. Freeze the files
   with the helper. Keep the original lock with the source and mask. Stop if freezing fails.
3. Produce an aligned candidate through the available authorized image editing
   workflow. A generated result is only a candidate, even if it looks perfect.
   A crop must return to the exact original coordinates on a full-size canvas.
   Keep the same color space and transparency unless the request changes them.
   Never derive permission from a difference image or expand a mask to pass
   a failed check. If the intended scope changes, start a new freeze from the
   accepted base before editing again.
4. Apply the mask with the helper. It restores protected pixels from the base,
   writes a new lossless PNG, reopens it and compares all four channels,
   including hidden RGB in transparent pixels. Use verify on the final delivery
   file after any copying or export. Retain the JSON verdict. Release only on
   PASS with zero changed pixels outside and a real change inside.
5. Inspect the saved image at native size and zoom. Check the requested change,
   texture, seams and protected details within the allowed area. A comparison
   cannot tell whether the mask selected the right object. If a check fails or
   cannot run, withhold the result as unverified and explain the specific gap.
   Report the new version and actual counts inside and outside, plus any
   visual uncertainty. For a separate media review reuse the same lock and
   verify command.

## Helper

Use Python 3 with Pillow. Replace TOOL with the absolute path to
`scripts/pixel_guard.py` next to this file. Use new paths for lock and output.

```text
python -I TOOL freeze base.png mask.png edit.json
python -I TOOL apply base.png mask.png edit.json candidate.png result_v2.png
python -I TOOL verify base.png mask.png edit.json result_v2.png
```

Inputs are upright, single-frame 8-bit RGB/RGBA PNG or RGB JPEG. Output is
RGBA PNG with the original ICC profile when present. An untagged candidate
must already use the base color space. Never run a paid edit or upload
   private media without the required permission. Equality means decoded RGBA samples
at identical coordinates. Other metadata and compressed file bytes can differ.
Do not silently flatten, downsample or reorient unsupported sources. Explain
the limitation and agree on a suitable working master if needed.
The lock detects changed inputs against a retained record. It cannot prove
who created that record or when.
