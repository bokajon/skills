"""Export a cut GLB for other tools: FBX (Unreal, Unity) and one STL per part (3D printing).

blender -b --factory-startup --python-exit-code 1 -P export.py -- <model.glb> [--fbx <out.fbx>] [--stl <out-folder>] [--height-mm 120]

--fbx   writes one FBX with the part hierarchy, pivots and the animation clips of the GLB (Unreal and Unity axes
        and scale settings, meshes with materials, textures embedded by path copy).
--stl   writes one binary STL per part into the folder (absolute path, must not exist yet or be empty), in the
        rest pose and at its world position, so the printed parts fit together. The cut closes every cut face with its own cap, so a part is a closed shell when the source
        was one. After merging vertices closer than 0.00001 every part gets one line, `PASS <name>` when it is closed, or
        `FAIL <name>` with its open and non-manifold edge counts. The file is written either way. A FAIL means the source mesh
        itself has holes there (common for generated meshes), repair it in the slicer or Blender. --height-mm scales the whole model to that height (default: model units are mm).
Existing files are never overwritten: the script stops first. Needs only Blender.
"""
import os
import sys

import bmesh
import bpy

args = sys.argv[sys.argv.index('--') + 1:]
src = args[0]
fbx = args[args.index('--fbx') + 1] if '--fbx' in args else None
stl = args[args.index('--stl') + 1] if '--stl' in args else None
height_mm = float(args[args.index('--height-mm') + 1]) if '--height-mm' in args else None
if not fbx and not stl:
    sys.exit(__doc__)
for path in (fbx, stl):
    if path and not os.path.isabs(path):
        sys.exit(f'Path must be absolute: {path}')
if fbx and os.path.exists(fbx):
    sys.exit(f'Target exists, choose a new name: {fbx}')
if stl and os.path.isdir(stl) and os.listdir(stl):
    sys.exit(f'Folder is not empty, choose a new name: {stl}')

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
scene = bpy.context.scene
meshes = sorted((o for o in scene.objects if o.type == 'MESH'), key=lambda o: o.name)

if fbx:
    os.makedirs(os.path.dirname(fbx), exist_ok=True)
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.export_scene.fbx(filepath=fbx, use_selection=True, apply_scale_options='FBX_SCALE_ALL',
                             bake_anim=True, bake_anim_use_nla_strips=False, bake_anim_use_all_actions=True,
                             add_leaf_bones=False, path_mode='COPY', embed_textures=True)
    print('FBX', fbx)

if stl:
    os.makedirs(stl, exist_ok=True)
    bpy.context.view_layer.update()
    for o in scene.objects:
        if o.animation_data:
            o.animation_data_clear()
    bpy.context.view_layer.update()
    low = [min((o.matrix_world @ v.co)[k] for o in meshes for v in o.data.vertices) for k in range(3)]
    high = [max((o.matrix_world @ v.co)[k] for o in meshes for v in o.data.vertices) for k in range(3)]
    factor = (height_mm / (high[2] - low[2])) if height_mm else 1.0
    for o in meshes:
        bm = bmesh.new()
        bm.from_mesh(o.data)
        bm.transform(o.matrix_world)
        bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-5)  # glTF splits vertices at UV and normal seams
        open_edges = sum(1 for e in bm.edges if len(e.link_faces) < 2)
        bad_edges = sum(1 for e in bm.edges if len(e.link_faces) > 2)
        bm.to_mesh(o.data)
        bm.free()
        o.parent = None
        o.matrix_world = o.matrix_world.Identity(4)
        o.scale = (factor, factor, factor)
        bpy.ops.object.select_all(action='DESELECT')
        o.select_set(True)
        bpy.context.view_layer.objects.active = o
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        target = os.path.join(stl, o.name + '.stl')
        bpy.ops.wm.stl_export(filepath=target, export_selected_objects=True)
        print('STL', o.name, len(o.data.polygons), 'faces')
        if open_edges or bad_edges:
            print('FAIL', o.name, f'not printable: {open_edges} open edges, {bad_edges} non-manifold edges (file written anyway)')
        else:
            print('PASS', o.name, 'closed, printable')
print('DONE')
