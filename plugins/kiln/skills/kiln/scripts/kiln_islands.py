"""List the loose islands of a GLB (face count, bounding box) as JSON. Changes nothing.

blender -b --factory-startup --python-exit-code 1 -P kiln_islands.py -- <source.glb> <islands.json>

Axes are the ones every cut script uses (glTF +Y up becomes Blender +Z up). All mesh objects are merged first.
"""
import json
import sys

import bmesh
import bpy

src, dst = sys.argv[sys.argv.index('--') + 1:][:2]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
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
by_vert = {}
for f in bm.faces:
    for v in f.verts:
        by_vert.setdefault(v.index, []).append(f.index)
seen = [False] * len(bm.faces)
out = []
for f in bm.faces:
    if seen[f.index]:
        continue
    seen[f.index] = True
    stack, n = [f], 0
    lo, hi = [1e9] * 3, [-1e9] * 3
    while stack:
        cur = stack.pop()
        n += 1
        for v in cur.verts:
            for k in range(3):
                lo[k] = min(lo[k], v.co[k])
                hi[k] = max(hi[k], v.co[k])
            for nb in by_vert[v.index]:
                if not seen[nb]:
                    seen[nb] = True
                    stack.append(bm.faces[nb])
    out.append({'faces': n, 'lo': lo, 'hi': hi})
json.dump({'triangles': len(bm.faces), 'islands': out}, open(dst, 'w'))
print('ISLANDS', len(out), 'TRIANGLES', len(bm.faces))
