"""Prompt for kind `one` (one asset per sheet).

python -I one_prompt.py --config <kiln.json> --name <catalogue id> --out <prompt.md> --png <sheet.png>

Reads the catalogue row (id, height_m, length_m, look) and kiln.json (game, styleRefs, styleText, world, tone, view),
fills templates/one-prompt.md and prints `NAMES <id>` and `HEIGHTS <id>=<h>` like make_prompt.py. Never overwrites.
"""
import argparse, json, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
ap = argparse.ArgumentParser()
ap.add_argument('--config', required=True); ap.add_argument('--name', required=True)
ap.add_argument('--out', required=True); ap.add_argument('--png', required=True)
a = ap.parse_args()
cfg = json.load(open(a.config, encoding='utf-8'))
cat = cfg['catalogue']
if not os.path.isabs(cat):
    cat = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(a.config))), cat)
header, row = None, None
for line in open(cat, encoding='utf-8'):
    if not line.strip().startswith('|'):
        continue
    cells = [c.strip() for c in line.strip().strip('|').split('|')]
    if header is None:
        if cells[0].lower() == 'id':
            header = [c.lower() for c in cells]
        continue
    if cells[0] == a.name:
        row = dict(zip(header, cells))
if row is None:
    sys.exit(f'not in the catalogue: {a.name}')
def num(t):
    m = re.search(r'[\d.]+', t or ''); return float(m.group()) if m else None
h, ln = num(row.get('height_m')), num(row.get('length_m'))
size = f'about {h:g} m tall' + (f' and {ln:g} m long' if ln else '') + f', measured against {cfg.get("yardstick", "a grown man")} who is not drawn'
tpl = open(os.path.join(HERE, '..', 'templates', 'one-prompt.md'), encoding='utf-8').read().strip()
refs = cfg.get('styleRefs', [])
vals = {'GAME': cfg['game'], 'STYLE_REFS': ' and '.join(refs) if refs else 'given with this call', 'STYLE_TEXT': cfg['styleText'],
        'WORLD': cfg['world'], 'TONE': cfg['tone'], 'VIEW': cfg['view'], 'SIZE_TEXT': size,
        'ASSET': f'{a.name.replace("_", " ").upper()}, {row["look"].rstrip(".")}', 'OUT_PNG': a.png}
for k, v in vals.items():
    tpl = tpl.replace('{{' + k + '}}', v)
if '{{' in tpl:
    sys.exit('unfilled placeholder left')
if '\u2014' in tpl or '\u2013' in tpl:
    print('WARNING: dash character in the prompt', file=sys.stderr)
if os.path.exists(a.out):
    sys.exit(f'exists, never overwritten: {a.out}')
open(a.out, 'w', encoding='utf-8', newline='\n').write(re.sub(r'\s*\n\s*', ' ', tpl) + '\n')
print('NAMES', a.name); print('HEIGHTS', f'{a.name}={h:g}'); print('PROMPT', a.out, len(tpl), 'characters')
