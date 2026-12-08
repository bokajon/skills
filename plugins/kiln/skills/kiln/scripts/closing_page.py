"""Write the closing page of one kiln set: sheet, cut sheet, game version, credits, time of each step.

python -I closing_page.py --out <library-folder> --title "Props set 3" --sheet <sheet.png> --cut-report <kiln-cut-report.json>
        --steps <steps.json> [--check <sheet-check.json>] [--meta <meta.json>] [--sheets-dir <folder with blatt-* dirs>]

meta.json (written by the runbook): {"credits": 50, "codex_model": "...", "tripo_task": "...", "notes": ["..."], "files": {"label": "path"}}.
Images are embedded as data URIs (page is one self-contained file; it works wherever it is served, without its neighbours). Also copies the sheet and the preview jpgs next to the page (never overwrites: an existing index.html stops the
script), writes index.html (dark, one file plus images). Paths of GLBs are shown as text, GLBs are not copied.
"""
import argparse
import base64
import urllib.parse
import html
import json
import os
import shutil
import sys

ap = argparse.ArgumentParser()
ap.add_argument('--out', required=True)
ap.add_argument('--title', required=True)
ap.add_argument('--sheet', required=True)
ap.add_argument('--cut-report', required=True)
ap.add_argument('--steps', required=True)
ap.add_argument('--check')
ap.add_argument('--meta')
ap.add_argument('--sheets-dir')
ap.add_argument('--url-base', help='http prefix that serves a file of the library, e.g. https://example.test/files?path= (kiln.json closingPageUrl.base)')
ap.add_argument('--url-root', help='folder that the path after --url-base is relative to (kiln.json closingPageUrl.rootDir)')
a = ap.parse_args()

os.makedirs(a.out, exist_ok=True)
page = os.path.join(a.out, 'index.html')
if os.path.exists(page):
    sys.exit(f'exists, never overwritten: {page}')
rep = json.load(open(a.cut_report, encoding='utf-8'))
steps = json.load(open(a.steps, encoding='utf-8'))['steps']
meta = json.load(open(a.meta, encoding='utf-8')) if a.meta else {}
chk = json.load(open(a.check, encoding='utf-8')) if a.check else None
sd = a.sheets_dir or os.path.dirname(a.cut_report)

imgs = []


def take(src, label):
    if os.path.exists(src):
        dst = os.path.join(a.out, os.path.basename(src))
        if not os.path.exists(dst):
            shutil.copy2(src, dst)
        imgs.append((label, os.path.basename(src)))


take(a.sheet, 'Painted sheet (Codex)')
for kind, label in (('schnitt', 'Cut, 4K'), ('spiel', 'Game version')):
    d = os.path.join(sd, f'blatt-{kind}_v{rep["version"]}')
    for n, text in (('01-ansichten-farbe.jpg', 'colour views'), ('02-auseinander-farbe.jpg', 'exploded, colour'), ('03-auseinander-textur.jpg', 'exploded, textured')):
        src = os.path.join(d, n)
        if os.path.exists(src):
            dst_name = f'{kind}-{n}'
            shutil.copy2(src, os.path.join(a.out, dst_name))
            imgs.append((f'{label}: {text}', dst_name))

e = html.escape
_tot = [s.get('seconds') for s in steps if s['step'] == 'total' and s.get('seconds')]
# two numbers, both shown: work = sum of the timed steps (plus the cut script's own steps), wall = start to finish
# of the whole run including waits, stops and hand-overs
work = sum(s.get('seconds') or 0 for s in steps if s['step'] != 'total') + sum(t.get('seconds') or 0 for t in rep.get('times', []))
wall_txt = f'<b>{_tot[0]:.0f} s</b> ({_tot[0] / 60:.0f} min)' if _tot else '<b>not recorded</b>'
rows = ''.join(f'<tr><td>{e(s["step"])}</td><td>{s.get("seconds", "")}</td><td>{e(s.get("note", ""))}</td></tr>' for s in steps)
rows += ''.join(f'<tr><td>cut: {e(t["step"])}</td><td>{t.get("seconds", "")}</td><td></td></tr>' for t in rep.get('times', []))
parts = ''.join(f'<tr><td>{e(p["name"])}</td><td>{p["cut_triangles"]}</td><td>{p["game_triangles"]}</td><td>{p.get("height_m_expected") or ""}</td></tr>' for p in rep['parts'])
def inline(f):
    # a relative src can 404 when a server serves the page from another path, so the images go in as data URIs
    mime = 'image/png' if f.lower().endswith('.png') else 'image/jpeg'
    return f'data:{mime};base64,' + base64.b64encode(open(os.path.join(a.out, f), 'rb').read()).decode()


figs = ''.join(f'<figure><img src="{inline(f)}"><figcaption>{e(l)}</figcaption></figure>' for l, f in imgs)
warn = ''
if chk and chk.get('warnings'):
    warn = '<h2>Warnings from the sheet check</h2><ul>' + ''.join(f'<li>{e(w)}</li>' for w in chk['warnings']) + '</ul>'
notes = ''.join(f'<li>{e(n)}</li>' for n in meta.get('notes', []) + rep.get('notes', []))
files = ''.join(f'<li>{e(k)}: <code>{e(v)}</code></li>' for k, v in {**meta.get('files', {}), 'cut GLB (4K)': rep['cut_glb'], 'game GLB': rep['game_glb']}.items())
open(page, 'w', encoding='utf-8').write(f'''<!doctype html><html lang="en"><meta charset="utf-8"><title>{e(a.title)}</title>
<style>body{{background:#161513;color:#e6e2d8;font:15px/1.5 system-ui,sans-serif;max-width:1100px;margin:2rem auto;padding:0 1rem}}
img{{max-width:100%;border:1px solid #333}}figure{{margin:1rem 0}}figcaption{{color:#a59f90}}table{{border-collapse:collapse}}
td,th{{border:1px solid #333;padding:.25rem .6rem;text-align:left}}code{{color:#d8b36a}}h1,h2{{font-weight:500}}</style>
<h1>{e(a.title)}</h1>
<p>{len(rep["parts"])} parts. Credits (Tripo, reference estimate): <b>{meta.get("credits", "not recorded")}</b>. Codex model: {e(str(meta.get("codex_model", "not recorded")))}. Work time (sum of the timed steps below and the cut steps): <b>{work:.0f} s</b>. Wall time (start to finish, including waits, stops and hand-overs): {wall_txt}.</p>
{figs}
<h2>Parts</h2><table><tr><th>part</th><th>triangles 4K cut</th><th>triangles game</th><th>height (m, table)</th></tr>{parts}</table>
<h2>Time of each step</h2><table><tr><th>step</th><th>seconds</th><th>note</th></tr>{rows}</table>
{warn}<h2>Files</h2><ul>{files}</ul>{('<h2>Notes</h2><ul>' + notes + '</ul>') if notes else ''}
</html>''')
print('page', page)
if a.url_base and a.url_root:
    rel = os.path.relpath(page, a.url_root).replace(os.sep, '/')
    if rel.startswith('..'):
        print('no url: page lies outside --url-root')
    else:
        print('url', a.url_base + urllib.parse.quote(rel))
