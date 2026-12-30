"""Renders the clips of a 3D model as raw passes for pixel art (Blender, headless).

blender -b --factory-startup --python-exit-code 1 -P render_passes.py -- <model.glb|fbx> <folder> [options]

Writes into <folder> (absolute path, created, must be empty):
  <clip>/<clip>_NN_colour.png   flat colors, no lighting, no anti-aliasing, SS times the cell size
  <clip>/<clip>_NN_light.png    white model under fixed studio light (the light steps come from it)
  passes.json                   cell size, supersampling, fps, clips and frame counts, camera numbers

Options:
  --clips a,b       clip names (default: every clip). `--list` prints the clips and stops.
  --fps 12          steps per second. Frames are taken at t = i / fps, so the motion moves in steps.
  --size 64         cell size in pixels, `64` or `48x64` (width x height)
  --samples 6       supersampling factor SS: every output pixel is decided from SS x SS samples
  --azimuth 90      camera direction around the vertical axis in degrees: 0 looks from -Y, 90 from +X,
                    -90 from -X, 180 from +Y. Models are built facing different ways, so render one clip at
                    90 and at -90 and keep the one where the figure faces the way the game needs.
  --elevation 0     camera angle above the horizon in degrees (0 = pure side view, 30 = three-quarter)
  --margin 3        empty pixels kept around the figure (room for the outline)
  --include-end     also render the pose at the very end of each clip (default: a loop closes without it)
  --colour-source texture|material   Workbench color: texture (default) or the material color

One camera for all frames and all clips: the frame is fitted once around every pose, the feet sit on the
bottom margin, so scale and ground stay the same from clip to clip. Existing files are never overwritten.
"""
import json
import math
import os
import sys

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []


def option(name, default=None, flag=False):
    if name in argv:
        i = argv.index(name)
        if flag:
            argv.pop(i)
            return True
        value = argv[i + 1]
        del argv[i:i + 2]
        return value
    return False if flag else default


want_list = option('--list', flag=True)
include_end = option('--include-end', flag=True)
only = option('--clips')
fps = float(option('--fps', 12))
size_text = str(option('--size', '64'))
samples = int(option('--samples', 6))
azimuth = float(option('--azimuth', 90))
elevation = float(option('--elevation', 0))
margin = int(option('--margin', 3))
colour_source = option('--colour-source', 'texture')
if not argv:
    sys.exit('Usage: -- <model> <folder> [options], see the top of render_passes.py')
src = argv[0]
out = argv[1] if len(argv) > 1 else ''
cell_w, cell_h = (int(v) for v in size_text.lower().split('x')) if 'x' in size_text.lower() else (int(size_text),) * 2
if samples < 1 or fps <= 0:
    sys.exit('--samples must be 1 or more and --fps above 0')

bpy.ops.wm.read_factory_settings(use_empty=True)
ext = os.path.splitext(src)[1].lower()
if ext in ('.glb', '.gltf'):
    bpy.ops.import_scene.gltf(filepath=src)
elif ext == '.fbx':
    bpy.ops.import_scene.fbx(filepath=src)
else:
    sys.exit(f'Only .glb, .gltf and .fbx are read, not {ext}')
scene = bpy.context.scene
# The glTF importer adds a helper sphere as bone shape for skeletons. It belongs to no model, so it is dropped.
helpers = {pb.custom_shape for o in scene.objects if o.type == 'ARMATURE' for pb in o.pose.bones if pb.custom_shape}
for h in helpers:
    bpy.data.objects.remove(h, do_unlink=True)
meshes = sorted((o for o in scene.objects if o.type == 'MESH'), key=lambda o: o.name)
if not meshes:
    sys.exit('The file has no mesh')
scene_fps = scene.render.fps / (scene.render.fps_base or 1)
actions = [a for a in bpy.data.actions if len(a.fcurves if hasattr(a, 'fcurves') else []) or len(getattr(a, 'slots', []))]
clips = {}
for a in sorted(actions, key=lambda a: a.name):
    # An FBX import can carry the same take once per object under names like 'Armature|take'; keep one per name.
    clips[a.name] = a
if want_list:
    for name, a in clips.items():
        seconds = (a.frame_range[1] - a.frame_range[0]) / scene_fps
        print(f'CLIP {name}  {seconds:.2f} s  {max(2, round(seconds * fps))} frames at {fps:g} fps')
    print('LISTED', len(clips))
    sys.exit(0)
if only:
    names = [n.strip() for n in only.split(',') if n.strip()]
    missing = [n for n in names if n not in clips]
    if missing:
        sys.exit(f'Clip missing: {missing}, available: {sorted(clips)}')
else:
    names = list(clips)
if not names:
    sys.exit('The file has no animation clips. A still model is rendered with --clips "" only after adding a clip.')
if not out or not os.path.isabs(out):
    sys.exit(f'Folder must be absolute: {out}')
os.makedirs(out, exist_ok=True)
if os.listdir(out):
    sys.exit(f'Folder is not empty, choose a new name: {out}')


def safe(name):
    return ''.join(c if c.isalnum() or c in '-_' else '-' for c in name)


def apply(action):
    for o in scene.objects:
        ad = o.animation_data
        if not ad:
            continue
        for track in list(ad.nla_tracks):
            ad.nla_tracks.remove(track)
        ad.action = action
        slots = getattr(action, 'slots', None)
        if slots is not None and len(slots):
            slot = next((s for s in slots if s.name_display == o.name), None)
            if slot is None and o.type == 'ARMATURE':
                slot = slots[0] if len(slots) == 1 else None
            if slot is None:
                ad.action = None
            else:
                ad.action_slot = slot


def times_of(action):
    start, end = action.frame_range
    seconds = (end - start) / scene_fps
    count = max(2, round(seconds * fps)) + (1 if include_end else 0)
    return [start + i * scene_fps / fps for i in range(count)]


def pose(frame):
    whole = math.floor(frame)
    scene.frame_set(whole, subframe=frame - whole)
    bpy.context.view_layer.update()


# Camera basis from azimuth and elevation (0 looks from -Y, +X is then right in the image).
az, el = math.radians(azimuth), math.radians(elevation)
look = Vector((math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el)))  # from the model to the camera
look.normalize()
up_world = Vector((0, 0, 1))
right = up_world.cross(look).normalized()
up = look.cross(right).normalized()

depsgraph = bpy.context.evaluated_depsgraph_get()


def bounds_in_view():
    lo, hi = [1e9, 1e9, 1e9], [-1e9, -1e9, -1e9]
    for o in meshes:
        e = o.evaluated_get(depsgraph)
        for c in e.bound_box:
            p = e.matrix_world @ Vector(c)
            v = (p.dot(right), p.dot(up), p.dot(look))
            for k in range(3):
                lo[k], hi[k] = min(lo[k], v[k]), max(hi[k], v[k])
    return lo, hi


# One fitted frame around every pose of every chosen clip.
lo, hi = [1e9] * 3, [-1e9] * 3
plan = {}
for name in names:
    apply(clips[name])
    plan[name] = times_of(clips[name])
    for t in plan[name]:
        pose(t)
        a, b = bounds_in_view()
        lo = [min(x, y) for x, y in zip(lo, a)]
        hi = [max(x, y) for x, y in zip(hi, b)]
width_units, height_units = hi[0] - lo[0], hi[1] - lo[1]
unit_per_px = max(width_units / max(1, cell_w - 2 * margin), height_units / max(1, cell_h - 2 * margin))
ortho = unit_per_px * max(cell_w, cell_h)  # ortho_scale covers the longer side of the render
centre_x = (lo[0] + hi[0]) / 2
bottom_y = lo[1] - margin * unit_per_px  # feet on the bottom margin
centre_y = bottom_y + cell_h * unit_per_px / 2

scene.render.engine = 'BLENDER_WORKBENCH'
scene.render.resolution_x, scene.render.resolution_y = cell_w * samples, cell_h * samples
scene.render.resolution_percentage = 100
scene.render.film_transparent = True
scene.render.image_settings.file_format = 'PNG'
scene.render.image_settings.color_mode = 'RGBA'
scene.render.image_settings.color_depth = '8'
scene.view_settings.view_transform = 'Standard'
scene.view_settings.look = 'None'
scene.display.render_aa = 'OFF'
sh = scene.display.shading
sh.show_cavity = False
sh.show_shadows = False
sh.show_object_outline = False
sh.show_specular_highlight = False
sh.use_world_space_lighting = False  # the studio light stays fixed to the camera, not to the model

cam_data = bpy.data.cameras.new('cam')
cam_data.type = 'ORTHO'
cam_data.ortho_scale = ortho
cam_data.clip_start, cam_data.clip_end = 0.01, 1000
cam = bpy.data.objects.new('cam', cam_data)
scene.collection.objects.link(cam)
scene.camera = cam
centre_world = right * centre_x + up * centre_y
cam.location = centre_world + look * 100  # depth does not matter for an orthographic camera
cam.rotation_euler = (-look).to_track_quat('-Z', 'Y').to_euler()
cam.data.shift_x = cam.data.shift_y = 0


def shoot(path, light):
    if light:
        sh.light = 'STUDIO'
        sh.color_type = 'SINGLE'
        sh.single_color = (1, 1, 1)
    else:
        sh.light = 'FLAT'
        sh.color_type = 'TEXTURE' if colour_source == 'texture' else 'MATERIAL'
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)


report = {}
for name in names:
    folder = os.path.join(out, safe(name))
    os.makedirs(folder)
    apply(clips[name])
    for i, t in enumerate(plan[name]):
        pose(t)
        stem = os.path.join(folder, f'{safe(name)}_{i:02d}')
        shoot(stem + '_colour.png', False)
        shoot(stem + '_light.png', True)
    report[name] = {'folder': safe(name), 'frames': len(plan[name]), 'seconds': (clips[name].frame_range[1] - clips[name].frame_range[0]) / scene_fps}
    print('CLIP', name, len(plan[name]), 'frames')
meta = {'cell': [cell_w, cell_h], 'samples': samples, 'fps': fps, 'azimuth': azimuth, 'elevation': elevation, 'margin': margin,
        'colour_source': colour_source, 'ortho_scale': ortho, 'units_per_pixel': unit_per_px, 'model': os.path.basename(src), 'clips': report}
with open(os.path.join(out, 'passes.json'), 'w', encoding='utf-8') as f:
    json.dump(meta, f, indent=1)
print('DONE', len(names), 'clips, cell', cell_w, 'x', cell_h, 'samples', samples)
