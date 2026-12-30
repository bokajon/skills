"""Snap building modules to the fixed grid: size, pivot, edges. Reports what Tripo missed as numbers.

blender -b --factory-startup --python-exit-code 1 -P modul_snap.py -- <modules.glb> <out.glb> <report.json> [raster=tools/kiln/modul_raster.json]

Each mesh object of the input is one module, named like a key of modul_raster.json (wall, corner, roof, ...;
a numeric or text suffix after '.' or '_v' is ignored). Per module: the bounding box is scaled per axis to the
table size (an axis stretch above `max_stretch` or below 1/max_stretch is flagged as BAD: the module is then
re-proportioned, not just snapped), the origin goes to the bottom center of the footprint, and the faces within
0.5 percent of the box sides are pulled exactly onto the box (so neighbors meet without hairline gaps). The
source is never touched; an existing target is refused. Report: size before, stretch factors, flags.
"""
import json, os, re, sys

import bpy
from mathutils import Vector

a = sys.argv[sys.argv.index('--') + 1:]
src, dst, rep = a[0], a[1], a[2]
raster_path = a[3] if len(a) > 3 else os.path.join(os.path.dirname(os.path.abspath(__file__)), 'modul_raster.json')
for p in (dst, rep):
    if os.path.exists(p):
        sys.exit(f'Target exists, choose a new name: {p}')
raster = json.load(open(raster_path, encoding='utf-8'))
mods = raster['modules']
limit = raster['max_stretch']

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
report = {}
for o in [o for o in bpy.context.scene.objects if o.type == 'MESH']:
    key = re.sub(r'(_v?\d+|\.\d+)$', '', o.name)
    key = key if key in mods else next((k for k in mods if o.name.startswith(k)), None)
    if key is None:
        report[o.name] = {'flag': 'UNKNOWN NAME, not snapped'}
        continue
    bpy.ops.object.select_all(action='DESELECT')
    o.select_set(True)
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.parent_clear(type='CLEAR_KEEP_TRANSFORM')
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    vs = o.data.vertices
    lo = Vector(tuple(min(v.co[k] for v in vs) for k in range(3)))
    hi = Vector(tuple(max(v.co[k] for v in vs) for k in range(3)))
    size = hi - lo
    want = Vector(mods[key]['size'])
    # Step 0 (added 2026-12-08 after the real Tripo run): Tripo hands parts over in its own unit and with the
    # long side on Y, so first (a) turn 90 degrees about Z when the table wants the long side on X but the part
    # has it on Y, then (b) scale uniformly so the longest side matches the table. Both are reported on their
    # own; the per-axis stretch below then measures only the proportion error Tripo made.
    turned = False
    if want.x >= want.y and size.y > size.x:
        for v in vs:
            v.co = Vector((v.co.y, -v.co.x, v.co.z))
        turned = True
        lo = Vector(tuple(min(v.co[k] for v in vs) for k in range(3)))
        hi = Vector(tuple(max(v.co[k] for v in vs) for k in range(3)))
        size = hi - lo
    unit = max(want) / max(size)
    size_raw = size.copy()
    for v in vs:
        v.co = (v.co - lo) * unit + lo * unit
    lo, hi, size = lo * unit, hi * unit, size * unit
    stretch =[want[k] / size[k] if size[k] > 1e-6 else 0 for k in range(3)]
    flags = [('xyz'[k] + ' stretch %.2f' % stretch[k]) for k in range(3) if stretch[k] > limit or stretch[k] < 1 / limit]
    centre = Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z))
    for v in vs:
        c = v.co - centre
        v.co = Vector((c.x * stretch[0], c.y * stretch[1], c.z * stretch[2]))
        for k, half in ((0, want.x / 2), (1, want.y / 2)):
            if abs(abs(v.co[k]) - half) < 0.005 * want[k]:
                v.co[k] = half if v.co[k] > 0 else -half
        if abs(v.co.z) < 0.005 * want.z:
            v.co.z = 0.0
        if abs(v.co.z - want.z) < 0.005 * want.z:
            v.co.z = want.z
    o.data.update()
    # The glTF import keeps the normals baked for the unsquashed shape; after the per-axis stretch they
    # point the old way. Drop them so the shading follows the squashed shape (checked 2026-12-08: custom
    # normals present before, gone after; the look change is small).
    bpy.context.view_layer.objects.active = o
    bpy.ops.mesh.customdata_custom_splitnormals_clear()
    for p in o.data.polygons:
        p.use_smooth = True
    o.name = key
    report[key] = {'turned_90_z': turned, 'unit_scale': round(unit, 3), 'size_raw': [round(x, 3) for x in size_raw],
                   'size_before': [round(x, 3) for x in size],'size_after': list(mods[key]['size']),
                   'stretch': [round(s, 3) for s in stretch], 'flag': 'BAD ' + ', '.join(flags) if flags else 'ok'}
bpy.ops.export_scene.gltf(filepath=dst, export_format='GLB', export_image_format='JPEG', export_extras=True)
json.dump(report, open(rep, 'w', encoding='utf-8'), indent=1)
for k, v in report.items():
    print('MODUL', k, v)
