"""Auto-cut: turn one Tripo sheet GLB (a grid of separate assets) into named parts and a game version.

python -I kiln_cut.py --glb <sheet.glb> --names a,b,c,... --grid 5x2 --out-dir <folder> --name <set-name>
        [--heights a=0.9,b=0.6,...] [--blender <blender.exe>] [--tris 6000] [--tex 2048]
        [--tris-min 4000 --tris-max 8000] [--teile-dir <folder for the parts file>]

Steps (each timed into the report): 1 islands (kiln_islands.py), 2 group the islands by position into the grid
and name them in prompt order (left to right, top row first), 3 write <name>_vN.teile.json and cut
(teile_schnitt.py, the 4K cut), 4 thin every part on its own (teile_ausduennen.py, the game version), 5 color
preview sheets for both (teile_vorschau.py + teile_blatt.py). Writes <out-dir>/<name>-schnitt_vN.glb,
<name>-spiel_vN.glb, blatt-*_vN folders, kiln-cut-report.json. Nothing existing is overwritten (new _vN).

Grouping: rows come from the vertical (Z) extents of the big islands, columns inside each row from the
horizontal extents; touching neighbors (no gap between two assets) stop the run with exit 1 and a list
(regenerate the sheet as _v2). The horizontal axis is the one of X/Y with the larger extent. With --heights the
four mirror orientations (left-right, top-bottom) are compared against the height table and the best one wins.
Exit 0 = exactly rows x cols non-empty groups and every game part inside the triangle range (or below it
because the part is smaller). Exit 1 = a check failed (details in the report and on stdout).
"""
import argparse
import itertools
import json
import math
import os
import re
import statistics
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ap = argparse.ArgumentParser()
ap.add_argument('--glb', required=True)
ap.add_argument('--names', required=True)
ap.add_argument('--grid', required=True)
ap.add_argument('--out-dir', required=True)
ap.add_argument('--name', required=True)
ap.add_argument('--heights', default='')
ap.add_argument('--blender', default=os.environ.get('KILN_BLENDER', 'blender'), help='path of blender (4.4 or newer), default: env KILN_BLENDER, else blender on PATH')
ap.add_argument('--tris', type=int, default=6000)
ap.add_argument('--tris-min', type=int, default=4000)
ap.add_argument('--tris-max', type=int, default=8000)
ap.add_argument('--tex', type=int, default=2048)
ap.add_argument('--teile-dir', default='')
ap.add_argument('--rebake', action='store_true', help='also write a game version with one texture per part (teile_rebake.py), optional, default off')
ap.add_argument('--rebake-max', type=int, default=2048)
a = ap.parse_args()

names = [n.strip() for n in a.names.split(',')]
cols, rows = (int(v) for v in a.grid.lower().split('x'))
if len(names) != cols * rows:
    sys.exit(f'{len(names)} names but grid {a.grid}')
os.makedirs(a.out_dir, exist_ok=True)
times, notes = [], []


def timed(label, fn):
    t = time.time()
    r = fn()
    times.append({'step': label, 'seconds': round(time.time() - t, 1)})
    print(f'TIME {label} {times[-1]["seconds"]} s', flush=True)
    return r


def blender(script, *args):
    cmd = [a.blender, '-b', '--factory-startup', '--python-exit-code', '1', '-P', os.path.join(HERE, script), '--', *args]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace')
    if p.returncode != 0:
        sys.exit(f'{script} failed:\n{p.stdout[-2000:]}\n{p.stderr[-2000:]}')
    return p.stdout


def next_free(path_fmt):
    v = 1
    while os.path.exists(path_fmt.format(v=v)):
        v += 1
    return path_fmt.format(v=v), v


def finish(report, code):
    json.dump(report, open(os.path.join(a.out_dir, 'kiln-cut-report.json'), 'w'), indent=1)
    sys.exit(code)


def best_turn(islands, rows, cols):
    """Tripo sometimes lays the sheet a few degrees off the axes (set 10: 10 degrees), so neighbors overlap in
    the horizontal projection. Return the turn in degrees about Z (smallest |turn| first) that gives every row at
    least `cols` separate bands, 0 if none is needed, None if no turn in +-35 degrees helps."""
    tot = sum(i['faces'] for i in islands)
    big_ = [i for i in islands if i['faces'] >= max(50, int(0.0005 * tot))]
    ex = [max(i['hi'][k] for i in big_) - min(i['lo'][k] for i in big_) for k in range(3)]
    base = 0 if ex[0] > ex[1] else 90

    def n_bands(items, phi):
        c, s = math.cos(math.radians(phi)), math.sin(math.radians(phi))
        iv = []
        for i in items:
            # the box diagonal only: a rotated blob does not fill its axis-aligned box corners (measured: set 10
            # shows 5 bands per row at 10 degrees this way, 4 with all four corners, and the cut then worked)
            pr = [i['lo'][0] * c + i['lo'][1] * s, i['hi'][0] * c + i['hi'][1] * s]
            iv.append((min(pr), max(pr)))
        iv.sort()
        merged = [list(iv[0])]
        for lo, hi in iv[1:]:
            if lo <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], hi)
            else:
                merged.append([lo, hi])
        return len(merged)

    zs = sorted(set(round((i['lo'][2] + i['hi'][2]) / 2, 4) for i in big_))
    mid = (min(zs) + max(zs)) / 2 if rows > 1 else None
    groups_ = [big_] if rows == 1 else [[i for i in big_ if (i['lo'][2] + i['hi'][2]) / 2 < mid],
                                       [i for i in big_ if (i['lo'][2] + i['hi'][2]) / 2 >= mid]]
    for d in sorted(range(-35, 36), key=abs):
        if all(g and n_bands(g, base + d) >= cols for g in groups_):
            return -d
    return None


# 1 islands (a sheet laid off-axis is turned about Z first)
isl_path = os.path.join(a.out_dir, f'{a.name}-inseln.json')
if not os.path.exists(isl_path):
    timed('inseln', lambda: blender('kiln_islands.py', a.glb, isl_path))
data = json.load(open(isl_path))
isl = data['islands']
turn = best_turn(isl, rows, cols)
if turn:
    turned, _ = next_free(os.path.join(a.out_dir, f'{a.name}-gedreht_v{{v}}.glb'))
    blender('teile_drehen.py', a.glb, turned, str(turn))
    notes.append(f'sheet turned {turn} degrees about Z before the cut ({turned})')
    print(f'TURN {turn} degrees -> {turned}', flush=True)
    a.glb = turned
    isl_path, _ = next_free(os.path.join(a.out_dir, f'{a.name}-gedreht-inseln_v{{v}}.json'))
    timed('inseln_gedreht', lambda: blender('kiln_islands.py', a.glb, isl_path))
    data = json.load(open(isl_path))
    isl = data['islands']
total = sum(i['faces'] for i in isl)
print('islands', len(isl), 'triangles', total)

# 2 grouping
big_min = max(50, int(0.0005 * total))
big = [i for i in isl if i['faces'] >= big_min]
ext = [max(i['hi'][k] for i in big) - min(i['lo'][k] for i in big) for k in range(3)]
hax = 0 if ext[0] > ext[1] else 1
vax = 2
print('horizontal axis', 'xyz'[hax], 'extents', [round(e, 3) for e in ext])


def centre(i, k):
    return (i['lo'][k] + i['hi'][k]) / 2


def cut_points(items, k, parts):
    """Merge overlapping [lo, hi] intervals along axis k; return parts-1 cut positions at the biggest gaps."""
    iv = sorted((i['lo'][k], i['hi'][k]) for i in items)
    merged = [list(iv[0])]
    for lo, hi in iv[1:]:
        if lo <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], hi)
        else:
            merged.append([lo, hi])
    if len(merged) < parts:
        return None, merged
    gaps = sorted(((merged[j + 1][0] - merged[j][1], (merged[j + 1][0] + merged[j][1]) / 2) for j in range(len(merged) - 1)),
                  reverse=True)[:parts - 1]
    return sorted(c for _, c in gaps), merged


def band(value, cuts):
    return sum(1 for c in cuts if value > c)


problems = []
row_cuts, merged_rows = cut_points(big, vax, rows) if rows > 1 else ([], None)
if row_cuts is None:
    problems.append(f'rows touch: only {len(merged_rows)} vertical bands for {rows} rows')
    row_cuts = []
groups = {}
for i in isl:
    groups.setdefault(band(centre(i, vax), row_cuts), []).append(i)
col_cuts = {}
if not problems:
    for r in range(rows):
        items = [i for i in groups.get(r, []) if i['faces'] >= big_min]
        if not items:
            problems.append(f'row {r} empty')
            continue
        cc, merged = cut_points(items, hax, cols) if cols > 1 else ([], None)
        if cc is None:
            problems.append(f'row {r}: neighbors touch, only {len(merged)} horizontal bands for {cols} assets')
            continue
        col_cuts[r] = cc
if problems:
    print('GROUPING FAILED')
    for p in problems:
        print(' -', p)
    finish({'ok': False, 'problems': problems, 'islands': len(isl)}, 1)

cells = {}
for r, items in groups.items():
    for i in items:
        cells.setdefault((r, band(centre(i, hax), col_cuts[r])), []).append(i)
if len(cells) != rows * cols:
    problems.append(f'{len(cells)} non-empty groups, expected {rows * cols}')


def cell_height(cell):
    items = cells[cell]
    return max(i['hi'][vax] for i in items) - min(i['lo'][vax] for i in items)


heights = {}
if a.heights:
    heights = {k: float(v) for k, v in (kv.split('=') for kv in a.heights.split(','))}

best = None
for flip_v, flip_h in itertools.product((False, True), repeat=2):
    order = []
    for rr in range(rows):
        r = (rows - 1 - rr) if not flip_v else rr
        for cc in range(cols):
            order.append((r, cc if not flip_h else cols - 1 - cc))
    if any(o not in cells for o in order):
        continue
    if heights:
        score = statistics.pstdev([math.log(cell_height(o) / heights[n]) for o, n in zip(order, names)])
    else:
        score = 0 if (not flip_v and not flip_h) else 1
    if best is None or score < best[0] - 1e-9:
        best = (score, order, flip_v, flip_h)
if best is None:
    finish({'ok': False, 'problems': problems + ['no orientation gives all groups non-empty']}, 1)
score, order, flip_v, flip_h = best
print(f'orientation flip_rows={flip_v} flip_cols={flip_h} height spread {score:.3f}')
if heights and score > 0.4:
    problems.append(f'part heights do not match the height table (log spread {score:.2f}): wrong grid order or assets off scale')

for r in range(rows):
    row = sorted((o for o in order if o[0] == r), key=lambda o: min(i['lo'][hax] for i in cells[o]))
    for p, q in zip(row, row[1:]):
        gap = min(i['lo'][hax] for i in cells[q]) - max(i['hi'][hax] for i in cells[p])
        width = max(i['hi'][hax] for i in cells[p]) - min(i['lo'][hax] for i in cells[p])
        if gap < 0.03 * width:
            notes.append(f'{names[order.index(p)]} and {names[order.index(q)]} nearly touch (gap {gap:.3f})')

# 3 parts file and the 4K cut
S = 9.0


def rule(name, cell):
    r, c = cell
    zc, hc = '(lo[2]+hi[2])/2', f'(lo[{hax}]+hi[{hax}])/2'
    zlo = row_cuts[r - 1] if r > 0 else -S
    zhi = row_cuts[r] if r < rows - 1 else S
    clo = col_cuts[r][c - 1] if c > 0 else -S
    chi = col_cuts[r][c] if c < cols - 1 else S
    return {'part': name, 'when': f'{zc} >= {zlo:.4f} and {zc} < {zhi:.4f} and {hc} >= {clo:.4f} and {hc} < {chi:.4f}'}


root = a.name.replace('-', '_')
spec = {'name': root, 'triangles': None, 'mode': 'loose', 'rotate_z_deg': 0, 'consts': {}, 'cuts': [],
        'rules': [rule(n, o) for n, o in zip(names, order)], 'default': names[0],
        'parts': [{'name': root, 'parent': None, 'pivot': [0, 0, 0], 'role': 'root', 'empty': True}] +
                 [{'name': n, 'parent': root, 'pivot': 'bottom', 'role': 'body'} for n in names]}
teile_dir = a.teile_dir or a.out_dir
os.makedirs(teile_dir, exist_ok=True)
teile, _ = next_free(os.path.join(teile_dir, a.name + '_v{v}.teile.json'))
json.dump(spec, open(teile, 'w'), indent=1)
cut_glb, v = next_free(os.path.join(a.out_dir, a.name + '-schnitt_v{v}.glb'))
out = timed('schnitt_4k', lambda: blender('teile_schnitt.py', teile, a.glb, cut_glb))
parts = {m.group(1): int(m.group(2)) for m in re.finditer(r'^OBJ (\S+) \S+ \[.*?\] (\d+)', out, re.M) if m.group(1) in names}
print('cut parts', parts)
empty = [n for n in names if parts.get(n, 0) == 0]
if empty:
    problems.append(f'empty parts after the cut: {empty}')

# 4 game version
game_glb, _ = next_free(os.path.join(a.out_dir, a.name + '-spiel_v{v}.glb'))
out2 = timed('ausduennen', lambda: blender('teile_ausduennen.py', cut_glb, game_glb, str(a.tris), '--tex', str(a.tex)))
game = {m.group(1): (int(m.group(2)), int(m.group(3))) for m in re.finditer(r'^THIN (\S+) (\d+) (\d+)', out2, re.M) if m.group(1) in names}
for n in names:
    if n not in game:
        problems.append(f'{n} missing in the game version')
        continue
    before, after = game[n]
    if after > a.tris_max or (after < a.tris_min and before >= a.tris_min):
        problems.append(f'{n}: {after} triangles in the game version, outside {a.tris_min}-{a.tris_max}')

# 4b optional: per-part texture (own UV, own size by the part's share); measured 2026-12-08: more texels per part, no visible gain
rebake_glb = None
if a.rebake:
    d4k, _ = next_free(os.path.join(a.out_dir, a.name + '-spiel-4k_v{v}.glb'))
    blender('teile_ausduennen.py', cut_glb, d4k, str(a.tris), '--tex', '4096')
    rebake_glb, _ = next_free(os.path.join(a.out_dir, a.name + '-spiel-rebake_v{v}.glb'))
    timed('rebake', lambda: blender('teile_rebake.py', d4k, rebake_glb, '--min', '512', '--max', str(a.rebake_max)))

# 4c texel density of cut and game version (texels per model unit; real meters need the height table)
dens = {}
for label, glb in (('cut', cut_glb), ('game', game_glb)):
    jp = glb[:-4] + '-texel.json'
    blender('texel_mess.py', glb, jp)
    dens[label] = [{'name': o['name'], 'texels_per_unit': o['texels_per_m'], 'tex': o['tex']} for o in json.load(open(jp))['objects']]

# 5 sheets
for label, glb in (('schnitt', cut_glb), ('spiel', game_glb)):
    prev = os.path.join(a.out_dir, f'vorschau-{label}_v{v}')
    sheet = os.path.join(a.out_dir, f'blatt-{label}_v{v}')

    def make(glb=glb, prev=prev, sheet=sheet, label=label):
        blender('teile_vorschau.py', glb, prev, '0.9')
        subprocess.run([sys.executable, '-I', os.path.join(HERE, 'teile_blatt.py'), prev, sheet, f'{a.name} {label}'],
                       check=True, capture_output=True)
    timed(f'blatt_{label}', make)

report = {'ok': not problems, 'problems': problems, 'notes': notes, 'name': a.name, 'version': v,
          'orientation': {'flip_rows': flip_v, 'flip_cols': flip_h, 'height_spread': round(score, 3)},
          'islands': len(isl), 'triangles_source': total, 'teile_json': teile, 'cut_glb': cut_glb, 'game_glb': game_glb,
          'parts': [{'name': n, 'cut_triangles': parts.get(n), 'game_triangles': game.get(n, (None, None))[1],
                     'height_m_expected': heights.get(n), 'height_model': round(cell_height(o), 3)} for n, o in zip(names, order)],
          'texel_density': dens, 'rebake_glb': rebake_glb, 'bytes': {'cut': os.path.getsize(cut_glb), 'game': os.path.getsize(game_glb)}, 'times': times}
print('REPORT ok' if report['ok'] else 'REPORT PROBLEMS', json.dumps(problems), json.dumps(notes))
finish(report, 0 if report['ok'] else 1)
