"""Measure a source mesh so a parts file can be written from numbers, not from guessing.

blender -b --factory-startup --python-exit-code 1 -P probe.py -- <source> [bins]

Prints, in the source axes after import (glTF files arrive with +Y up turned into Blender's +Z up; the cut script
works in the same axes): bounding box, triangle count, number of loose islands with the largest ones (face count and
bounding box), and for each axis a histogram of triangle centers. Gaps in a histogram are where a cut costs little
(a thin neck between two parts); big islands are parts that need no cut. Use `--` before the arguments. Changes nothing.
"""
import sys

import bmesh
import bpy

args = sys.argv[sys.argv.index('--') + 1:]
src = args[0]
bins = int(args[1]) if len(args) > 1 else 24
bpy.ops.wm.read_factory_settings(use_empty=True)
ext = src.lower().rsplit('.', 1)[-1]
{'glb': bpy.ops.import_scene.gltf, 'gltf': bpy.ops.import_scene.gltf, 'fbx': bpy.ops.import_scene.fbx,
 'obj': bpy.ops.wm.obj_import, 'stl': bpy.ops.wm.stl_import, 'ply': bpy.ops.wm.ply_import,
 'usd': bpy.ops.wm.usd_import, 'usda': bpy.ops.wm.usd_import, 'usdc': bpy.ops.wm.usd_import,
 'usdz': bpy.ops.wm.usd_import}[ext](filepath=src)
bm = bmesh.new()
for obj in [o for o in bpy.context.scene.objects if o.type == 'MESH']:
    part = bmesh.new()
    part.from_mesh(obj.data)
    part.transform(obj.matrix_world)
    mesh = bpy.data.meshes.new('tmp')
    part.to_mesh(mesh)
    bm.from_mesh(mesh)
    part.free()
bmesh.ops.triangulate(bm, faces=bm.faces[:])
bm.faces.ensure_lookup_table()
bm.faces.index_update()
low = [min(v.co[k] for v in bm.verts) for k in range(3)]
high = [max(v.co[k] for v in bm.verts) for k in range(3)]
print('PROBE triangles', len(bm.faces), 'verts', len(bm.verts))
print('PROBE bbox low', [round(v, 3) for v in low], 'high', [round(v, 3) for v in high],
      'size', [round(h - l, 3) for l, h in zip(low, high)])

by_vert = {}
for f in bm.faces:
    for v in f.verts:
        by_vert.setdefault(v.index, []).append(f)
seen, groups = {}, []
for f in bm.faces:
    if f.index in seen:
        continue
    seen[f.index] = len(groups)
    stack, members = [f], []
    while stack:
        cur = stack.pop()
        members.append(cur)
        for v in cur.verts:
            for nb in by_vert[v.index]:
                if nb.index not in seen:
                    seen[nb.index] = len(groups)
                    stack.append(nb)
    groups.append(members)
groups.sort(key=len, reverse=True)
print('PROBE islands', len(groups))
for g in groups[:12]:
    vs = [v.co for f in g for v in f.verts]
    print('PROBE island faces', len(g), 'low', [round(min(c[k] for c in vs), 3) for k in range(3)],
          'high', [round(max(c[k] for c in vs), 3) for k in range(3)])

centres = [f.calc_center_median() for f in bm.faces]
for k, axis in enumerate('xyz'):
    span = (high[k] - low[k]) or 1.0
    counts = [0] * bins
    for c in centres:
        counts[min(bins - 1, int((c[k] - low[k]) / span * bins))] += 1
    top = max(counts)
    print(f'PROBE hist {axis}  {low[k]:.3f} .. {high[k]:.3f}')
    for i, n in enumerate(counts):
        print(f'  {low[k] + span * i / bins:8.3f} {n:8d} ' + '#' * round(40 * n / top))
