"""Check page G: assemble all snapped modules into one test scene, measure gaps and size errors, write an HTML report.

blender -b --factory-startup --python-exit-code 1 -P modul_pruefen.py -- <snapped.glb> <out-prefix> [raster=tools/kiln/modul_raster.json]

Test scene: a wall row (wall, door_wall, window_wall, wall, 2 m pitch) with corner posts at both ends, a beam on
top, two roof pieces over the row, a fence row in front, a stair and a chimney beside it. Measured, as numbers:
size error per module (percent against the table), seam gap between row neighbors (should be 0.000 m after the
snap; a positive number is a gap, a negative one an overlap), top-of-row height spread. Writes <prefix>.png (the
assembled scene), <prefix>.json and <prefix>_report.html (self-contained, image embedded). Existing files are
refused. The page is a static report, not an interactive three.js scene: the numbers are the check.
"""
import base64, json, math, os, sys

import bpy
from mathutils import Vector

a = sys.argv[sys.argv.index('--') + 1:]
src, prefix = a[0], a[1]
raster_path = a[2] if len(a) > 2 else os.path.join(os.path.dirname(os.path.abspath(__file__)), 'modul_raster.json')
for ext in ('.png', '.json', '_report.html'):
    if os.path.exists(prefix + ext):
        sys.exit(f'Target exists, choose a new prefix: {prefix + ext}')
raster = json.load(open(raster_path, encoding='utf-8'))
mods = raster['modules']
tol = raster['tolerance_percent']
pitch = raster['grid_m']

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
sc = bpy.context.scene
src_obj = {o.name: o for o in sc.objects if o.type == 'MESH'}


def bbox(o):
    pts = [o.matrix_world @ Vector(c) for c in o.bound_box]
    return Vector(min(p[k] for p in pts) for k in range(3)), Vector(max(p[k] for p in pts) for k in range(3))


rows = []
for key, spec in mods.items():
    o = src_obj.get(key)
    if o is None:
        rows.append({'module': key, 'status': 'MISSING'})
        continue
    lo, hi = bbox(o)
    size = hi - lo
    err = [100 * (size[k] - spec['size'][k]) / spec['size'][k] for k in range(3)]
    rows.append({'module': key, 'size': [round(v, 3) for v in size], 'want': spec['size'],
                 'error_percent': [round(e, 2) for e in err],
                 'status': 'ok' if max(abs(e) for e in err) <= tol else 'SIZE ERROR'})


def put(key, loc, rot=0.0):
    src_o = src_obj.get(key)
    if src_o is None:
        return None
    o = src_o.copy()
    o.data = src_o.data
    sc.collection.objects.link(o)
    o.location = loc
    o.rotation_euler = (0, 0, rot)
    return o


row = ['wall', 'door_wall', 'window_wall', 'wall']
placed = []
x = 0.0
for key in row:
    placed.append(put(key, (x + pitch / 2, 0, 0)))
    x += pitch
total = x
put('corner', (-0.2, 0, 0))
put('corner', (total + 0.2, 0, 0))
for i in range(4):
    put('beam', (i * pitch + pitch / 2, 0, 2.4))
for i in range(4):
    put('roof', (i * pitch + pitch / 2, 0, 2.4))
for i in range(4):
    put('fence', (i * pitch + pitch / 2, -2.0, 0))
put('stair', (total + 2.0, -1.0, 0))
put('chimney', (total + 0.9, 1.5, 0))

bpy.context.view_layer.update()
# seam gaps between row neighbors, measured on the real vertices of the placed copies
gaps = []
for i in range(len(placed) - 1):
    if placed[i] is None or placed[i + 1] is None:
        continue
    r = max((placed[i].matrix_world @ v.co).x for v in placed[i].data.vertices)
    l = min((placed[i + 1].matrix_world @ v.co).x for v in placed[i + 1].data.vertices)
    gaps.append({'between': [row[i], row[i + 1]], 'gap_m': round(l - r, 4)})
tops = [bbox(o)[1].z for o in placed if o is not None]
spread = round(max(tops) - min(tops), 4) if tops else None

# camera and light
sc.render.engine = 'BLENDER_WORKBENCH'
sc.display.shading.light = 'STUDIO'
sc.display.shading.color_type = 'TEXTURE'
sc.render.resolution_x, sc.render.resolution_y = 1400, 800
sc.render.film_transparent = False
bpy.context.scene.world = bpy.data.worlds.new('w')
bpy.context.scene.world.color = (0.12, 0.12, 0.14)
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
sc.collection.objects.link(cam)
sc.camera = cam
ctr = Vector((total / 2 + 1.0, -0.5, 1.4))
cam.location = ctr + Vector((0.0, -1.0, 0.45)).normalized() * 13.0 + Vector((-3.0, 0, 0))
direction = ctr - cam.location
cam.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()
cam.data.lens = 35
sc.render.filepath = prefix + '.png'
bpy.ops.render.render(write_still=True)

result = {'modules': rows, 'seams': gaps, 'row_top_spread_m': spread, 'tolerance_percent': tol}
json.dump(result, open(prefix + '.json', 'w', encoding='utf-8'), indent=1)
img64 = base64.b64encode(open(prefix + '.png', 'rb').read()).decode()
bad = [r for r in rows if r['status'] != 'ok'] + [g for g in gaps if abs(g['gap_m']) > 0.01]
trs = ''.join('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td class="%s">%s</td></tr>' % (
    r['module'], r.get('size', ''), r.get('want', ''), r.get('error_percent', ''),
    'ok' if r['status'] == 'ok' else 'bad', r['status']) for r in rows)
gs = ''.join('<tr><td>%s + %s</td><td class="%s">%.4f m</td></tr>' % (
    g['between'][0], g['between'][1], 'ok' if abs(g['gap_m']) <= 0.01 else 'bad', g['gap_m']) for g in gaps)
html = f"""<!doctype html><meta charset="utf-8"><title>Module check G</title>
<style>body{{background:#1b1b20;color:#ddd;font:14px sans-serif;margin:24px}}table{{border-collapse:collapse;margin:12px 0}}
td,th{{border:1px solid #444;padding:4px 10px;text-align:left}}.ok{{color:#9c9}}.bad{{color:#f77}}img{{max-width:100%}}</style>
<h1>Module check G</h1><p>{'All checks passed.' if not bad else str(len(bad)) + ' problem(s) found, see red rows.'}
Tolerance {tol} percent. Source: {os.path.basename(src)}.</p><img src="data:image/png;base64,{img64}">
<h2>Size per module (m, error in percent)</h2><table><tr><th>module</th><th>measured</th><th>table</th><th>error %</th><th>status</th></tr>{trs}</table>
<h2>Seams in the wall row (gap, negative = overlap)</h2><table>{gs}</table><p>Top-of-row height spread: {spread} m.</p>"""
open(prefix + '_report.html', 'w', encoding='utf-8').write(html)
print('PRUEFUNG', 'OK' if not bad else 'PROBLEMS %d' % len(bad), json.dumps(result)[:400])
