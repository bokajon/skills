"""Stand-in modules for testing modul_snap.py and modul_pruefen.py: ten boxes that miss the table like Tripo does.

blender -b --factory-startup --python-exit-code 1 -P modul_standin.py -- <out.glb>
Sizes are off by -12 to +15 percent, pivots sit at the center, one module (stair) is 1.6 times too long.
"""
import os, sys

import bpy

dst = sys.argv[sys.argv.index('--') + 1]
if os.path.exists(dst):
    sys.exit(f'Target exists, choose a new name: {dst}')
bpy.ops.wm.read_factory_settings(use_empty=True)
rows = [('wall', (1.9, 0.22, 2.5), (0.5, 0.4, 0.3)), ('corner', (0.45, 0.42, 2.3), (0.3, 0.2, 0.15)),
        ('roof', (2.2, 2.1, 0.85), (0.3, 0.3, 0.35)), ('window_wall', (2.05, 0.19, 2.35), (0.5, 0.45, 0.4)),
        ('door_wall', (1.95, 0.2, 2.6), (0.45, 0.35, 0.3)), ('beam', (2.1, 0.18, 0.21), (0.35, 0.22, 0.12)),
        ('plank_wall', (2.0, 0.12, 2.3), (0.55, 0.42, 0.3)), ('fence', (1.8, 0.1, 1.1), (0.4, 0.3, 0.2)),
        ('stair', (3.2, 1.0, 1.2), (0.4, 0.4, 0.4)), ('chimney', (0.8, 0.85, 2.1), (0.4, 0.38, 0.36))]
for i, (name, size, col) in enumerate(rows):
    bpy.ops.mesh.primitive_cube_add(size=1, location=(i * 3, 0, size[2] / 2))
    o = bpy.context.active_object
    o.scale = size
    bpy.ops.object.transform_apply(scale=True)
    o.name = name
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    m.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (*col, 1)
    o.data.materials.append(m)
bpy.ops.export_scene.gltf(filepath=dst, export_format='GLB')
