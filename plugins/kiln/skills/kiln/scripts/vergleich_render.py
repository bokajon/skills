"""Close-up render of one part for before/after texture comparisons: same camera for every file.
blender -b --factory-startup --python-exit-code 1 -P vergleich_render.py -- <glb> <out.png> <part-name> [size=1400]
Workbench, flat texture color, no shading, so only texture sharpness differs. Camera: front view (-Y), tight on the part."""
import sys, bpy
from mathutils import Vector
a = sys.argv[sys.argv.index('--') + 1:]
glb, out, part = a[0], a[1], a[2]; size = int(a[3]) if len(a) > 3 else 1400
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=glb)
sc = bpy.context.scene
ob = next(o for o in sc.objects if o.type == 'MESH' and o.name.startswith(part))
for o in sc.objects:
    if o.type == 'MESH' and o is not ob: o.hide_render = True
corners = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
lo = Vector((min(c[i] for c in corners) for i in range(3))); hi = Vector((max(c[i] for c in corners) for i in range(3)))
ctr = (lo + hi) / 2; ext = max(hi.x - lo.x, hi.z - lo.z)
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); sc.collection.objects.link(cam)
cam.data.type = 'ORTHO'; cam.data.ortho_scale = ext * 0.5   # zoom: half of the object, texture detail visible
cam.location = (ctr.x, ctr.y - 10, ctr.z + (hi.z - lo.z) * 0.15); cam.rotation_euler = (1.5708, 0, 0); sc.camera = cam
sc.render.engine = 'BLENDER_WORKBENCH'
sh = sc.display.shading; sh.light = 'FLAT'; sh.color_type = 'TEXTURE'; sh.show_object_outline = False
sc.display.render_aa = '32'
sc.render.resolution_x = sc.render.resolution_y = size; sc.render.film_transparent = False
sc.view_settings.view_transform = 'Standard'
sc.render.filepath = out; sc.render.image_settings.file_format = 'PNG'
bpy.ops.render.render(write_still=True)
print('RENDERED', out)
