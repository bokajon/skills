"""Check a painted asset sheet: count the separate objects on the plain dark background.

python -I sheet_check.py <sheet.png> --count 10 [--grid 5x2] [--heights a=0.9,b=0.6,...] [--out report.json]
                          [--thr 38] [--min-area 0.0004] [--grow 5]

Background = median colour of the image border. Foreground = pixels farther than --thr from it (max channel
difference), grown by --grow pixels so a glow or a thin wire stays one object, labelled as connected blobs
(blobs under --min-area of the image are dust). Exit 0 = exactly --count blobs, none touching the border;
exit 1 = otherwise (the report says what). With --heights (metres, in prompt order) it also compares the
blob heights with the table: it fits one pixels-per-metre scale and warns about every object more than 35 %
off it (an asset drawn too large or too small against the shared scale). Order = rows top to bottom,
left to right inside a row.
"""
import argparse
import json
import sys

import numpy as np
from PIL import Image

ap = argparse.ArgumentParser()
ap.add_argument('sheet')
ap.add_argument('--count', type=int, required=True)
ap.add_argument('--grid', default='')
ap.add_argument('--heights', default='')
ap.add_argument('--out', default='')
ap.add_argument('--thr', type=int, default=38)
ap.add_argument('--min-area', type=float, default=0.0004)
ap.add_argument('--grow', type=int, default=5)
a = ap.parse_args()

img = Image.open(a.sheet).convert('RGB')
W, H = img.size
scale = 800 / max(W, H)
small = img.resize((max(1, round(W * scale)), max(1, round(H * scale))), Image.LANCZOS)
px = np.asarray(small).astype(np.int16)
border = np.concatenate([px[0], px[-1], px[:, 0], px[:, -1]])
bg = np.median(border, axis=0)
mask = np.abs(px - bg).max(axis=2) > a.thr
g = max(1, round(a.grow * scale)) if a.grow else 0
for _ in range(g):
    m = mask.copy()
    m[1:] |= mask[:-1]; m[:-1] |= mask[1:]; m[:, 1:] |= mask[:, :-1]; m[:, :-1] |= mask[:, 1:]
    mask = m

h, w = mask.shape
label = np.zeros((h, w), dtype=np.int32)
n = 0
for y0 in range(h):
    for x0 in range(w):
        if mask[y0, x0] and not label[y0, x0]:
            n += 1
            stack = [(y0, x0)]
            label[y0, x0] = n
            while stack:
                y, x = stack.pop()
                for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    yy, xx = y + dy, x + dx
                    if 0 <= yy < h and 0 <= xx < w and mask[yy, xx] and not label[yy, xx]:
                        label[yy, xx] = n
                        stack.append((yy, xx))
blobs = []
for i in range(1, n + 1):
    ys, xs = np.nonzero(label == i)
    if len(ys) < a.min_area * h * w:
        continue
    # undo the growth for the reported box
    box = [int(xs.min() + g), int(ys.min() + g), int(xs.max() - g), int(ys.max() - g)]
    box = [round(v / scale) for v in box]
    blobs.append({'box': box, 'area': int(len(ys))})

rows_n = int(a.grid.split('x')[1]) if a.grid else 1
if blobs:
    order = sorted(blobs, key=lambda b: (b['box'][1] + b['box'][3]) / 2)
    per = max(1, round(len(order) / rows_n))
    ordered = []
    for r in range(rows_n):
        row = order[r * per:(r + 1) * per] if r < rows_n - 1 else order[r * per:]
        ordered += sorted(row, key=lambda b: b['box'][0])
    blobs = ordered
for i, b in enumerate(blobs, 1):
    b['index'] = i
    b['height_px'] = b['box'][3] - b['box'][1]
    b['touches_border'] = b['box'][0] <= 2 or b['box'][1] <= 2 or b['box'][2] >= W - 3 or b['box'][3] >= H - 3

report = {'sheet': a.sheet, 'size': [W, H], 'background': [int(v) for v in bg], 'expected': a.count,
          'found': len(blobs), 'blobs': blobs, 'warnings': []}
if len(blobs) != a.count:
    report['warnings'].append(f'found {len(blobs)} objects, expected {a.count}')
for b in blobs:
    if b['touches_border']:
        report['warnings'].append(f"object {b['index']} touches the image border")
if a.heights and len(blobs) == a.count:
    items = [kv.split('=') for kv in a.heights.split(',')]
    hs = [float(v) for _, v in items]
    ppm = float(np.median([b['height_px'] / hm for b, hm in zip(blobs, hs)]))
    report['px_per_metre'] = round(ppm, 1)
    for b, (name, hm) in zip(blobs, items):
        ratio = b['height_px'] / (float(hm) * ppm)
        b['name'], b['scale_ratio'] = name, round(ratio, 2)
        if ratio > 1.35 or ratio < 0.65:
            report['warnings'].append(f"{name} drawn at {ratio:.2f} x its table height (too {'large' if ratio > 1 else 'small'})")
if a.out:
    json.dump(report, open(a.out, 'w', encoding='utf-8'), indent=1)
print(json.dumps({k: v for k, v in report.items() if k != 'blobs'}, indent=1))
for b in blobs:
    print('BLOB', b['index'], b.get('name', ''), b['box'], 'h', b['height_px'], b.get('scale_ratio', ''))
sys.exit(0 if len(blobs) == a.count and not any('border' in w for w in report['warnings']) else 1)
