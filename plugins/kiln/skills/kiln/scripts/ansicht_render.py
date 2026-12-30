"""Textured turntable stills of a whole GLB (workbench, flat texture color): one PNG per angle.

blender -b --factory-startup --python-exit-code 1 -P ansicht_render.py -- <glb> <out-prefix> [angles=0,45,90,180] [size=1200]

Angle 0 = looking from -Y at the model (Blender axes after glTF import, Z up), then turning about Z. Writes
<out-prefix>_a<angle>.png; an existing file is refused. Same camera for every file of one comparison.
"""
import math, os, sys
import bpy
from mathutils import Vector
a = sys.argv[sys.argv.index('--') + 1:]
glb, prefix = a[0], a[1]
angles = [float(v) for v in (a[2] if len(a) > 2 else '0,45,90,180').split(',')]
size = int(a[3]) if len(a) > 3 else 1200
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=glb)
sc = bpy.context.scene
ms = [o for o in sc.objects if o.type == 'MESH']
pts = [o.matrix_world @ Vector(c) for o in ms for c in o.bound_box]
lo = Vector(min(p[i] for p in pts) for i in range(3))
hi = Vector(max(p[i] for p in pts) for i in range(3))
ctr = (lo + hi) / 2
radius = max((hi - lo).length / 2, 0.01)
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
sc.collection.objects.link(cam)
cam.data.type = 'ORTHO'
cam.data.ortho_scale = radius * 2.05
sc.camera = cam
sc.render.engine = 'BLENDER_WORKBENCH'
sh = sc.display.shading
sh.light = 'FLAT'
sh.color_type = 'TEXTURE'
sh.show_object_outline = False
sc.display.render_aa = '32'
sc.render.resolution_x = sc.render.resolution_y = size
sc.view_settings.view_transform = 'Standard'
sc.render.image_settings.file_format = 'PNG'
for ang in angles:
    out = f'{prefix}_a{int(ang)}.png'
    if os.path.exists(out):
        sys.exit(f'exists: {out}')
    r = math.radians(ang)
    d = Vector((math.sin(r), -math.cos(r), 0.25)).normalized() * radius * 4
    cam.location = ctr + d
    cam.rotation_euler = (ctr - cam.location).to_track_quat('-Z', 'Y').to_euler()
    sc.render.filepath = out
    bpy.ops.render.render(write_still=True)
    print('RENDERED', out)
