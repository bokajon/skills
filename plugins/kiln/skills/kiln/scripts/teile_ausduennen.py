"""Thin every mesh part of a cut GLB on its own and shrink its textures (game version of a cut).

blender -b --factory-startup --python-exit-code 1 -P teile_ausduennen.py -- <cut.glb> <new-target.glb> <default-triangles> [name=triangles ...] [--tex 2048]

Each mesh object gets its own Decimate (collapse) modifier, so parts never merge. Node names, parents,
origins (pivots), UVs and the glTF extras (role) stay. Images larger than --tex (default 2048) are scaled
down. The source file is never touched, an existing target is refused.
"""
import os
import sys

import bmesh
import bpy

args = sys.argv[sys.argv.index('--') + 1:]
tex = 2048
if '--tex' in args:
    i = args.index('--tex')
    tex = int(args[i + 1])
    del args[i:i + 2]
src, dst, default = args[0], args[1], int(args[2])
budget = {k: int(v) for k, v in (a.split('=') for a in args[3:])}
if os.path.exists(dst):
    sys.exit(f'Target exists, choose a new name: {dst}')

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
scene = bpy.context.scene
for o in [o for o in scene.objects if o.type == 'MESH']:
    # weld the vertices that glTF import split along UV seams and hard normals; without this
    # Decimate sees every seam as an open border and tears holes (UVs stay per loop)
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    bm.to_mesh(o.data)
    bm.free()
    before = sum(len(p.vertices) - 2 for p in o.data.polygons)
    goal = budget.get(o.name, default)
    if before > goal:
        bpy.ops.object.select_all(action='DESELECT')
        o.select_set(True)
        bpy.context.view_layer.objects.active = o
        m = o.modifiers.new('thin', 'DECIMATE')
        m.ratio = goal / before
        bpy.ops.object.modifier_apply(modifier=m.name)
    after = sum(len(p.vertices) - 2 for p in o.data.polygons)
    print('THIN', o.name, before, after)
for img in bpy.data.images:
    if img.size[0] > tex or img.size[1] > tex:
        print('TEX', img.name, tuple(img.size), '->', tex)
        img.scale(min(img.size[0], tex), min(img.size[1], tex))
bpy.ops.export_scene.gltf(filepath=dst, export_format='GLB', export_image_format='JPEG', export_image_quality=88, export_extras=True)
print('BYTES', os.path.getsize(dst))
