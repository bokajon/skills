"""Catalogue and prompt helper for kiln.

python -I make_prompt.py nextset  --catalogue <katalog.md>
python -I make_prompt.py pick     --catalogue <katalog.md> [--names a,b,c] [--count 10]
python -I make_prompt.py prompt   --config <kiln.json> --kind props --names a,b,... --out <prompt.md> --png <sheet.png>
python -I make_prompt.py mark     --catalogue <katalog.md> --names a,b,... --set N

Catalogue = a markdown file with one table (header row `| id | name | status | height_m | length_m | look | rests on |`):
status is `open` or `set N`; height_m is the true height in metres (the scale table of the prompt); length_m is
optional (long things); look is the one-sentence description drawn into the prompt; "rests on" names the design
line the asset stands on. Rows keep their order; `pick` takes the named assets, else the first --count open ones.
`prompt` fills the template (kind template from kiln.json `kinds.<kind>.template`, else templates/ of this skill)
from kiln.json: game, styleRefs, styleText, world, tone, view, yardstick, kinds.<kind>.grid. Prints the asset
ids in prompt order, one line `NAMES a,b,c` and one line `HEIGHTS a=0.9,...` for the other scripts.
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WORDS = {1: 'one', 2: 'two', 3: 'three', 4: 'four', 5: 'five', 6: 'six', 7: 'seven', 8: 'eight', 9: 'nine', 10: 'ten', 12: 'twelve'}


def read_catalogue(path):
    lines = open(path, encoding='utf-8').read().splitlines()
    rows, header = [], None
    for idx, line in enumerate(lines):
        if not line.strip().startswith('|'):
            continue
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if header is None:
            if cells and cells[0].lower() == 'id':
                header = [c.lower() for c in cells]
            continue
        if set(line.replace('|', '').strip()) <= set('-: '):
            continue
        row = dict(zip(header, cells))
        row['_line'] = idx
        rows.append(row)
    return lines, rows


def num(text):
    m = re.search(r'[\d.]+', text or '')
    return float(m.group()) if m else None


ap = argparse.ArgumentParser()
ap.add_argument('cmd', choices=['nextset', 'pick', 'prompt', 'mark'])
ap.add_argument('--catalogue')
ap.add_argument('--config')
ap.add_argument('--kind', default='props')
ap.add_argument('--names', default='')
ap.add_argument('--count', type=int, default=10)
ap.add_argument('--out')
ap.add_argument('--png')
ap.add_argument('--set', type=int)
a = ap.parse_args()

if a.cmd == 'nextset':
    _, rows = read_catalogue(a.catalogue)
    sets = [int(m.group(1)) for r in rows for m in [re.match(r'set\s+(\d+)', r.get('status', ''))] if m]
    print(max(sets, default=0) + 1)
elif a.cmd == 'pick':
    _, rows = read_catalogue(a.catalogue)
    byid = {r['id']: r for r in rows}
    if a.names:
        names = [n.strip() for n in a.names.split(',')]
        missing = [n for n in names if n not in byid]
        if missing:
            sys.exit(f'not in the catalogue: {missing}')
        taken = [n for n in names if byid[n]['status'].lower() != 'open']
        if taken:
            print('WARNING already made:', taken, file=sys.stderr)
    else:
        names = [r['id'] for r in rows if r['status'].lower() == 'open'][:a.count]
    print(','.join(names))
elif a.cmd == 'mark':
    lines, rows = read_catalogue(a.catalogue)
    byid = {r['id']: r for r in rows}
    for n in a.names.split(','):
        r = byid[n.strip()]
        cells = lines[r['_line']].strip().strip('|').split('|')
        header_cells = [c.strip().lower() for c in next(l for l in lines if l.strip().lower().startswith('| id')).strip().strip('|').split('|')]
        cells[header_cells.index('status')] = f' set {a.set} '
        lines[r['_line']] = '|' + '|'.join(cells) + '|'
    open(a.catalogue, 'w', encoding='utf-8', newline='\n').write('\n'.join(lines) + '\n')
    print('marked', a.names, 'as set', a.set)
elif a.cmd == 'prompt':
    cfg = json.load(open(a.config, encoding='utf-8'))
    kind = cfg['kinds'][a.kind]
    cat = cfg['catalogue']
    if not os.path.isabs(cat):
        cat = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(a.config))), cat)
    _, rows = read_catalogue(cat)
    byid = {r['id']: r for r in rows}
    names = [n.strip() for n in a.names.split(',')]
    cols, nrows = (int(v) for v in kind['grid'].split('x'))
    if len(names) != cols * nrows:
        sys.exit(f'{len(names)} assets but grid {kind["grid"]}')
    items, table, heights = [], [], []
    for i, n in enumerate(names, 1):
        r = byid[n]
        label = n.replace('_', ' ').upper()
        items.append(f'({i}) {label}, {r["look"].rstrip(".")}')
        h, ln = num(r.get('height_m')), num(r.get('length_m'))
        text = f'{n.replace("_", " ")} about {h:g} m tall'
        if ln:
            text += f' and {ln:g} m long'
        table.append(text)
        heights.append(f'{n}={h:g}')
    tpl_path = kind.get('template') or os.path.join(HERE, '..', 'templates', f'{a.kind}-prompt.md')
    tpl = open(tpl_path, encoding='utf-8').read().strip()
    refs = cfg.get('styleRefs', [])
    ref_text = ' and '.join(f'{p}' for p in refs) if refs else 'given with this call'
    rowtext = f'top row 1-{cols}' if nrows == 2 else f'{nrows} rows of {cols}'
    if nrows == 2:
        rowtext += f', bottom row {cols + 1}-{cols * 2}'
    fill = {'GAME': cfg['game'], 'STYLE_REFS': ref_text, 'STYLE_TEXT': cfg['styleText'], 'WORLD': cfg['world'], 'TONE': cfg['tone'],
            'VIEW': cfg.get('view', ''), 'COUNT_WORD': WORDS.get(len(names), str(len(names))), 'ROW_TEXT': rowtext,
            'ASSET_LIST': '; '.join(items), 'YARDSTICK': cfg['yardstick'], 'SCALE_TABLE': ', '.join(table),
            'ROWS_WORD': WORDS.get(nrows, str(nrows)), 'COLS_WORD': WORDS.get(cols, str(cols)), 'OUT_PNG': a.png}
    for k, v in fill.items():
        tpl = tpl.replace('{{' + k + '}}', v)
    left = re.findall(r'\{\{\w+\}\}', tpl)
    if left:
        sys.exit(f'unfilled placeholders: {left}')
    if '\u2014' in tpl or '\u2013' in tpl:
        print('WARNING: dash character in the prompt', file=sys.stderr)
    if os.path.exists(a.out):
        sys.exit(f'exists, never overwritten: {a.out}')
    open(a.out, 'w', encoding='utf-8', newline='\n').write(re.sub(r'\s*\n\s*', ' ', tpl) + '\n')
    print('NAMES', ','.join(names))
    print('HEIGHTS', ','.join(heights))
    print('PROMPT', a.out, len(tpl), 'characters')
