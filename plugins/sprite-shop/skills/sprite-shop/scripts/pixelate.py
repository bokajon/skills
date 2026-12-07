"""Turns the raw passes of `render_passes.py` into pixel art: fixed palette, light steps, 1 px outline.

python -I pixelate.py <passes-folder> <new-folder> [options]        (needs Pillow and numpy)

Reads <passes-folder> (never changed) and writes into <new-folder> (created, must be empty):
  <clip>/frame_NN.png    one image per step, transparent background, cell size
  <clip>_sheet.png       all frames of the clip in a row (or a grid with --columns)
  <clip>.webp            animated, lossless, enlarged with nearest-neighbour (--scale)
  palette.json           the palette, every colour in the sheets comes from it
  palette.png            the palette as swatches, base colours in rows, steps across
  atlas.json             cell size, fps, frame rectangles in the sheets, for an engine
  report.json            measured numbers: colours used, held-part match, flicker

Options:
  --palette 32       most colours in all sheets together, outline included (default 32)
  --steps 3          light steps per base colour: 1 flat, 2 shadow + base, 3 shadow + base + light
  --light-cuts a,b   luminance limits between the steps in 0..1 (default: split the lit pixels in equal thirds)
  --outline #16120f  colour of the 1 px outline around the silhouette, `none` for no outline
  --clean / --no-clean   a pixel without a neighbour of its own colour takes the colour around it (default on)
  --hold-top N       flicker fix: the top N rows of the figure (from the crown down) are taken from frame 0
                     in every frame and only moved by whole pixels (best match). Frames where less than
                     --hold-min (default 0.3) of the pixels match are left alone. The move is found on the
                     top --hold-match-rows rows (default: half of N), the head without the shoulders.
  --palette-file f   use the colours of a palette.json from an earlier run (same palette in the next batch)
  --scale 4          enlargement of the WebP, whole numbers only
  --columns N        sheet columns (default: all frames in one row)
  --fps N            override the frame rate of the WebP and atlas

The sheets and frames carry only palette colours, the outline colour and full transparency.
"""
import json
import os
import sys

import numpy as np
from PIL import Image

argv = sys.argv[1:]


def option(name, default=None, flag=False):
    if name in argv:
        i = argv.index(name)
        if flag:
            argv.pop(i)
            return True
        value = argv[i + 1]
        del argv[i:i + 2]
        return value
    return default


palette_size = int(option('--palette', 32))
steps = int(option('--steps', 3))
cuts_text = option('--light-cuts')
outline_text = option('--outline', '#16120f')
clean_on = not option('--no-clean', flag=True)
option('--clean', flag=True)
hold_rows = int(option('--hold-top', 0))
hold_min = float(option('--hold-min', 0.3))
match_rows = int(option('--hold-match-rows', 0))
palette_file = option('--palette-file')
scale = int(option('--scale', 4))
columns = int(option('--columns', 0))
fps_override = option('--fps')
if len(argv) < 2:
    sys.exit(__doc__)
src, dst = argv[0], argv[1]
if steps not in (1, 2, 3):
    sys.exit('--steps is 1, 2 or 3')
with open(os.path.join(src, 'passes.json'), encoding='utf-8') as f:
    meta = json.load(f)
W, H = meta['cell']
SS = meta['samples']
fps = float(fps_override or meta['fps'])
os.makedirs(dst, exist_ok=True)
if os.listdir(dst):
    sys.exit(f'Folder is not empty, choose a new name: {dst}')
OUTLINE = None if outline_text == 'none' else tuple(int(outline_text.lstrip('#')[i:i + 2], 16) for i in (0, 2, 4))


def load_clip(info):
    """Returns colour samples (n, H*SS, W*SS, 3) in 0..255, alpha (n, H*SS, W*SS) bool, light (n, H*SS, W*SS) 0..1."""
    colour, alpha, light = [], [], []
    for i in range(info['frames']):
        stem = os.path.join(src, info['folder'], f"{info['folder']}_{i:02d}")
        c = np.asarray(Image.open(stem + '_colour.png').convert('RGBA'))
        l = np.asarray(Image.open(stem + '_light.png').convert('RGBA'))
        colour.append(c[..., :3])
        alpha.append(c[..., 3] >= 128)
        light.append(l[..., :3].astype(np.float32).mean(axis=2) / 255.0)
    return np.array(colour), np.array(alpha), np.array(light)


def kmeans(points, k, iterations=25):
    """Farthest-point seeding, then plain k-means. Deterministic. Returns centres (k, 3) rounded."""
    points = points.astype(np.float32)
    centres = [points[0]]
    dist = ((points - centres[0]) ** 2).sum(1)
    while len(centres) < k and dist.max() > 0:
        centres.append(points[int(dist.argmax())])
        dist = np.minimum(dist, ((points - centres[-1]) ** 2).sum(1))
    centres = np.array(centres)
    for _ in range(iterations):
        assign = ((points[:, None, :] - centres[None]) ** 2).sum(2).argmin(1)
        for j in range(len(centres)):
            chosen = points[assign == j]
            if len(chosen):
                centres[j] = chosen.mean(0)
    return np.rint(centres).astype(np.int32)


def ramp(c):
    """Shadow cooler and darker, base, light warmer and brighter."""
    clamp = lambda v: int(max(0, min(255, round(v))))
    shadow = (clamp(c[0] * 0.56), clamp(c[1] * 0.56), clamp(c[2] * 0.66))
    light = (clamp(c[0] * 1.3 + 10), clamp(c[1] * 1.25 + 6), clamp(c[2] * 1.15))
    mid = tuple(int(v) for v in c)
    return {1: [mid], 2: [shadow, mid], 3: [shadow, mid, light]}[steps]


clips = meta['clips']
loaded = {}
sample_points = []
for name, info in clips.items():
    colour, alpha, light = load_clip(info)
    loaded[name] = (colour, alpha, light)
    flat = colour[alpha]
    if len(flat):
        sample_points.append(flat[:: max(1, len(flat) // 40000)])
if not sample_points:
    sys.exit('Nothing opaque was rendered. Check --azimuth and the model in render_passes.py.')
points = np.concatenate(sample_points)

if palette_file:
    with open(palette_file, encoding='utf-8') as f:
        old = json.load(f)
    base = np.array(old['base'], dtype=np.int32)
    steps = old['steps']
    cuts = old.get('cuts')
else:
    base_count = max(1, (palette_size - (1 if OUTLINE else 0)) // steps)
    base = kmeans(points, base_count)
    cuts = None
K = len(base)
table = [ramp(c) for c in base]  # table[k][s] = rgb
if steps == 3 and cuts is None and not cuts_text:
    lum = np.concatenate([v[2][v[1]] for v in loaded.values()])
    cuts = [float(np.quantile(lum, 1 / 3)), float(np.quantile(lum, 2 / 3))]
elif steps == 2 and cuts is None and not cuts_text:
    lum = np.concatenate([v[2][v[1]] for v in loaded.values()])
    cuts = [float(np.quantile(lum, 0.5))]
if cuts_text:
    cuts = [float(v) for v in cuts_text.split(',')]
cuts = cuts or []
if len(cuts) != steps - 1:
    sys.exit(f'--light-cuts needs {steps - 1} number(s) for --steps {steps}')


def decide(colour, alpha, light):
    """One palette index per output pixel (-1 = empty): every sample votes, the majority wins."""
    n = colour.shape[0]
    flat = colour.reshape(-1, 3).astype(np.float32)
    nearest = np.empty(len(flat), dtype=np.int32)
    for start in range(0, len(flat), 200000):
        part = flat[start:start + 200000]
        nearest[start:start + 200000] = ((part[:, None, :] - base[None].astype(np.float32)) ** 2).sum(2).argmin(1)
    nearest = nearest.reshape(n, H * SS, W * SS)
    step = np.zeros_like(nearest)
    for c in cuts:
        step += (light > c).astype(np.int32)
    vote = nearest * steps + step
    vote = np.where(alpha, vote, -1)
    blocks = vote.reshape(n, H, SS, W, SS).transpose(0, 1, 3, 2, 4).reshape(n, H, W, SS * SS)
    opaque = (blocks >= 0).sum(-1)
    counts = np.stack([(blocks == v).sum(-1) for v in range(K * steps)], axis=-1)
    best = counts.argmax(-1)
    return np.where(opaque * 2 >= SS * SS, best, -1).astype(np.int32)


def clean(idx):
    out = idx.copy()
    for y in range(1, H - 1):
        for x in range(1, W - 1):
            v = idx[y, x]
            if v < 0:
                continue
            near = [idx[y, x + 1], idx[y, x - 1], idx[y + 1, x], idx[y - 1, x]]
            if all(n >= 0 for n in near) and v not in near:
                wide = [idx[y + dy, x + dx] for dy in (-1, 0, 1) for dx in (-1, 0, 1) if (dx or dy) and idx[y + dy, x + dx] >= 0]
                pool = near + wide
                out[y, x] = max(set(pool), key=pool.count)
    return out


def crown_of(idx):
    rows = np.where((idx >= 0).any(1))[0]
    return int(rows[0]) if len(rows) else 0


def head_offset(first, frame, crown, cut):
    """Whole-pixel move of frame 0's head in this frame: the offset where most head pixels are identical."""
    zone = first[crown:min(cut, crown + (match_rows or max(4, (cut - crown) // 2)))]
    ys, xs = np.nonzero(zone >= 0)
    ys = ys + crown
    best, best_score = (0, 0), -1
    for dy in range(-3, 4):
        for dx in range(-3, 4):
            y2, x2 = ys + dy, xs + dx
            ok = (y2 >= 0) & (y2 < H) & (x2 >= 0) & (x2 < W)
            score = int((frame[y2[ok], x2[ok]] == first[ys[ok], xs[ok]]).sum())
            if score > best_score:
                best, best_score = (dx, dy), score
    return best, best_score / max(1, len(ys))


def hold(frames, rows):
    first = frames[0]
    crown = crown_of(first)
    cut = min(H, crown + rows)
    head = first.copy()
    head[cut:] = -1
    head = clean(head) if clean_on else head
    out, matches = [], []
    for f in frames:
        (dx, dy), match = head_offset(first, f, crown, cut)
        matches.append(round(match, 3))
        if match < hold_min:
            out.append(f)
            continue
        g = f.copy()
        g[:max(0, cut + dy)] = -1
        shifted = np.full_like(g, -1)
        ys, xs = np.nonzero(head >= 0)
        y2, x2 = ys + dy, xs + dx
        ok = (y2 >= 0) & (y2 < H) & (x2 >= 0) & (x2 < W)
        shifted[y2[ok], x2[ok]] = head[ys[ok], xs[ok]]
        take = shifted >= 0
        g[take] = shifted[take]
        out.append(g)
    return out, matches


def silhouette_outline(idx):
    """1 px outline outside the silhouette (4-neighbours), so no figure pixel is lost."""
    occupied = idx >= 0
    padded = np.pad(occupied, 1)
    touch = padded[1:-1, 2:] | padded[1:-1, :-2] | padded[2:, 1:-1] | padded[:-2, 1:-1]
    return (~occupied) & touch


palette = [tuple(int(v) for v in table[k][s]) for k in range(K) for s in range(steps)]
OUT_INDEX = len(palette)


def to_rgba(idx, outline):
    img = np.zeros((H, W, 4), dtype=np.uint8)
    lut = np.array(palette + ([OUTLINE] if OUTLINE else []), dtype=np.uint8)
    solid = idx >= 0
    img[solid, :3] = lut[idx[solid]]
    img[solid, 3] = 255
    if OUTLINE:
        img[outline, :3] = OUTLINE
        img[outline, 3] = 255
    return img


def flicker_percent(frames, rows):
    """Share of pixels in the top `rows` rows (best whole-pixel alignment) that change colour from one frame to the next."""
    crown = crown_of(frames[0])
    changed = total = 0
    for i, a in enumerate(frames):
        b = frames[(i + 1) % len(frames)]
        top_a = a[crown:crown + rows]
        ys, xs = np.nonzero(top_a >= 0)
        ys = ys + crown
        best = None
        for dy in range(-2, 3):
            for dx in range(-3, 4):
                y2, x2 = ys + dy, xs + dx
                ok = (y2 >= 0) & (y2 < H) & (x2 >= 0) & (x2 < W)
                same = int((b[y2[ok], x2[ok]] == a[ys[ok], xs[ok]]).sum())
                if best is None or same > best[0]:
                    best = (same, int(ok.sum()))
        changed += best[1] - best[0]
        total += best[1]
    return round(100 * changed / max(1, total), 1)


report, atlas, used_colours = {}, {'cell': [W, H], 'fps': fps, 'clips': {}}, set()
for name, info in clips.items():
    colour, alpha, light = loaded[name]
    frames = [clean(f) if clean_on else f for f in decide(colour, alpha, light)]
    row = {}
    top_rows = max(8, hold_rows or H // 3)
    row['flicker_top_before_percent'] = flicker_percent(frames, top_rows)
    if hold_rows:
        frames, matches = hold(frames, hold_rows)
        row['hold_match'] = matches
        row['hold_frames_left_alone'] = sum(1 for m in matches if m < hold_min)
        row['flicker_top_after_percent'] = flicker_percent(frames, top_rows)
    rgba = [to_rgba(f, silhouette_outline(f)) for f in frames]
    os.makedirs(os.path.join(dst, info['folder']))
    images = []
    for i, a in enumerate(rgba):
        im = Image.fromarray(a, 'RGBA')
        im.save(os.path.join(dst, info['folder'], f'frame_{i:02d}.png'))
        images.append(im)
        used_colours |= {tuple(int(v) for v in c[:3]) for c in a.reshape(-1, 4) if c[3]}
    cols = columns or len(images)
    rows = -(-len(images) // cols)
    sheet = Image.new('RGBA', (cols * W, rows * H), (0, 0, 0, 0))
    rects = []
    for i, im in enumerate(images):
        x, y = (i % cols) * W, (i // cols) * H
        sheet.paste(im, (x, y))
        rects.append([x, y, W, H])
    sheet.save(os.path.join(dst, f"{info['folder']}_sheet.png"))
    big = [im.resize((W * scale, H * scale), Image.NEAREST) for im in images]
    big[0].save(os.path.join(dst, f"{info['folder']}.webp"), save_all=True, append_images=big[1:], duration=round(1000 / fps), loop=0, lossless=True)
    atlas['clips'][name] = {'sheet': f"{info['folder']}_sheet.png", 'frames': rects}
    row['frames'] = len(images)
    report[name] = row
    print('CLIP', name, row)

with open(os.path.join(dst, 'palette.json'), 'w', encoding='utf-8') as f:
    json.dump({'base': base.tolist(), 'steps': steps, 'cuts': cuts, 'outline': list(OUTLINE) if OUTLINE else None,
               'colours': ['#%02x%02x%02x' % c for c in palette] + (['#%02x%02x%02x' % OUTLINE] if OUTLINE else [])}, f, indent=1)
sw = 16
pal = Image.new('RGBA', (steps * sw + (sw if OUTLINE else 0), K * sw), (0, 0, 0, 0))
for k in range(K):
    for s in range(steps):
        pal.paste(Image.new('RGBA', (sw, sw), palette[k * steps + s] + (255,)), (s * sw, k * sw))
if OUTLINE:
    pal.paste(Image.new('RGBA', (sw, sw), OUTLINE + (255,)), (steps * sw, 0))
pal.save(os.path.join(dst, 'palette.png'))
with open(os.path.join(dst, 'atlas.json'), 'w', encoding='utf-8') as f:
    json.dump(atlas, f, indent=1)
summary = {'colours_available': len(palette) + (1 if OUTLINE else 0), 'colours_used': len(used_colours | ({OUTLINE} if OUTLINE else set())),
           'cell': [W, H], 'samples': SS, 'clips': report}
with open(os.path.join(dst, 'report.json'), 'w', encoding='utf-8') as f:
    json.dump(summary, f, indent=1)
print('DONE', 'colours available', summary['colours_available'], 'used', summary['colours_used'])
