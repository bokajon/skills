"""Color-coded preview of a GLB: every part gets its own color, plus an exploded view.

blender -b --factory-startup --python-exit-code 1 -P preview.py -- <model.glb> <folder> [spread] [clip] [frames]

Writes one PNG per view into <folder> (absolute path, created, must be empty) and `parts.json` with the name,
color and parent of every part. `sheet.py` turns that into preview sheets with a legend.
Views: colour_front/right/back/left/top (parts colored), exploded_colour and exploded_texture (every part pushed
away from the center of its parent, factor `spread`, default 0.9). With `clip` and `frames` that many evenly spaced
frames of the clip are also rendered with texture (clip_000.png ...). Front is +X, up is +Z (Blender axes after
the import). Existing files are never overwritten: the script stops first.
"""
import colorsys
import json
import math
import os
import sys

import bpy
if bpy.app.version < (4, 4, 0):
    raise RuntimeError("Blender 4.4 or newer is required for action slots")
from mathutils import Matrix, Vector

args = sys.argv[sys.argv.index('--') + 1:]
src, out = args[0], args[1]
spread = float(args[2]) if len(args) > 2 else 0.9
clip = args[3] if len(args) > 3 else ''
frames = int(args[4]) if len(args) > 4 else 0
if not os.path.isabs(out):
    sys.exit(f'Folder must be absolute: {out}')
os.makedirs(out, exist_ok=True)
if os.listdir(out):
    sys.exit(f'Folder is not empty, choose a new name: {out}')

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
scene = bpy.context.scene
meshes = sorted((o for o in scene.objects if o.type == 'MESH'), key=lambda o: o.name)
parents = {o.name: (o.parent.name if o.parent else None) for o in scene.objects}

# Well separated colors: hue in golden-angle steps, brightness alternates in three levels.
info = []
for i, o in enumerate(meshes):
    r, g, b = colorsys.hsv_to_rgb((i * 0.618034) % 1.0, 0.75 if i % 2 else 0.95, (1.0, 0.8, 0.62)[i % 3])
    o.color = (r, g, b, 1)
    info.append({'name': o.name, 'colour': '#%02x%02x%02x' % (round(r * 255), round(g * 255), round(b * 255)), 'parent': parents[o.name]})
with open(os.path.join(out, 'parts.json'), 'w', encoding='utf-8') as f:
    json.dump(info, f, ensure_ascii=False, indent=1)

scene.render.engine = 'BLENDER_WORKBENCH'
scene.display.shading.light = 'STUDIO'
scene.display.shading.show_cavity = True
scene.render.resolution_x = 1000
scene.render.resolution_y = 1000
scene.render.film_transparent = True
cam_data = bpy.data.cameras.new('cam')
cam_data.type = 'ORTHO'
cam = bpy.data.objects.new('cam', cam_data)
scene.collection.objects.link(cam)
scene.camera = cam


def bounds(objs):
    pts = [o.matrix_world @ Vector(c) for o in objs for c in o.bound_box]
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return lo, hi


def shoot(name, direction, colour, box=None):
    bpy.context.view_layer.update()
    lo, hi = box or bounds(meshes)
    centre = (lo + hi) / 2
    cam_data.ortho_scale = max(hi - lo) * 1.12
    d = Vector(direction).normalized()
    cam.location = centre + d * 5
    cam.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler()
    scene.display.shading.color_type = 'OBJECT' if colour else 'TEXTURE'
    scene.render.filepath = os.path.join(out, name + '.png')
    bpy.ops.render.render(write_still=True)


VIEWS = {'front': (1, 0, 0), 'right': (0, -1, 0), 'back': (-1, 0, 0), 'left': (0, 1, 0), 'top': (0.02, 0, 1)}
for name, d in VIEWS.items():
    shoot('colour_' + name, d, True)

if clip and frames:
    action = bpy.data.actions.get(clip)
    if not action:
        sys.exit(f'Clip missing: {clip}, available: {[a.name for a in bpy.data.actions]}')
    for o in scene.objects:
        ad = o.animation_data
        if not ad:
            continue
        for track in list(ad.nla_tracks):
            ad.nla_tracks.remove(track)
        ad.action = action
        slot = next((s for s in action.slots if s.name_display == o.name), None)
        if slot is None:
            ad.action = None
        else:
            ad.action_slot = slot
    start, end = action.frame_range
    steps = [round(start + (end - start) * k / frames) for k in range(frames)]
    # One fixed crop for all frames, else the camera zooms with every movement.
    lo, hi = Vector((1e9,) * 3), Vector((-1e9,) * 3)
    for step in steps:
        scene.frame_set(step)
        bpy.context.view_layer.update()
        a, b = bounds(meshes)
        lo, hi = Vector(map(min, lo, a)), Vector(map(max, hi, b))
    for k, step in enumerate(steps):
        scene.frame_set(step)
        shoot('clip_%03d' % k, (0.75, -0.65, 0.25), False, (lo, hi))
    scene.frame_set(int(start))

# Explosion: every part moves away from the center of its parent, children travel with their parent.
bpy.context.view_layer.update()
for o in scene.objects:
    if o.animation_data:
        o.animation_data_clear()
world = {o.name: o.matrix_world.copy() for o in meshes}
centres = {}
for o in meshes:
    a, b = bounds([o])
    centres[o.name] = (a + b) / 2
offsets = {}


def offset_of(name):
    if name in offsets:
        return offsets[name]
    parent = parents.get(name)
    if parent in centres:
        offsets[name] = offset_of(parent) + (centres[name] - centres[parent]) * spread
    else:
        offsets[name] = Vector((0, 0, 0))
    return offsets[name]


for o in meshes:
    o.parent = None
    o.matrix_world = Matrix.Translation(offset_of(o.name)) @ world[o.name]
shoot('exploded_colour', (0.75, -0.65, 0.25), True)
shoot('exploded_texture', (0.75, -0.65, 0.25), False)
print('DONE', len(meshes))
