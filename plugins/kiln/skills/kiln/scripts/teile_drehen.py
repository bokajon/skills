"""Blender script: turn a GLB about the world Z axis and export it as a new GLB (never overwrites).

blender -b --factory-startup --python-exit-code 1 -P teile_drehen.py -- <in.glb> <out.glb> <degrees>
Used by kiln_cut.py when Tripo laid a sheet of assets a few degrees off the axes.
"""
import math
import os
import sys

import bpy
from mathutils import Matrix

src, dst, deg = sys.argv[sys.argv.index('--') + 1:][:3]
if os.path.exists(dst):
    sys.exit(f'exists, never overwritten: {dst}')
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
for o in [o for o in bpy.context.scene.objects if o.parent is None]:
    o.matrix_world = Matrix.Rotation(math.radians(float(deg)), 4, 'Z') @ o.matrix_world
bpy.context.view_layer.update()
bpy.ops.export_scene.gltf(filepath=dst, export_format='GLB')
