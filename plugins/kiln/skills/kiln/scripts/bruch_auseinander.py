"""Push the fragments of a bruchstuecke.py result apart for a picture: frag nodes move away from the common center.

blender -b --factory-startup --python-exit-code 1 -P bruch_auseinander.py -- <in.glb> <out.glb> [factor=0.5]
"""
import os, sys

import bpy
from mathutils import Vector

a = sys.argv[sys.argv.index('--') + 1:]
src, dst = a[0], a[1]
factor = float(a[2]) if len(a) > 2 else 0.5
if os.path.exists(dst):
    sys.exit(f'Target exists, choose a new name: {dst}')
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
frags = [o for o in bpy.context.scene.objects if o.type == 'MESH']
ctr = sum((o.location for o in frags), Vector()) / len(frags)
for o in frags:
    d = o.location - ctr
    d.y *= 2.0
    o.location = o.location + d * factor
bpy.ops.export_scene.gltf(filepath=dst, export_format='GLB', export_image_format='JPEG')
