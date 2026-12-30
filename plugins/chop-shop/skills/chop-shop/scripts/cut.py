"""Cut a one-piece mesh (for example a Tripo GLB) into movable parts, driven by a parts file.

blender -b --factory-startup --python-exit-code 1 -P cut.py -- <parts.json> <source.glb> <target.glb>

All position values live in the parts file (`<name>.parts.json`), never in this script. Steps: import and
merge the source into one mesh, thin it to `triangles` (optional), cut it along the planes in `cuts` so the edges
come out straight, give every face (mode "faces") or every loose island (mode "loose") a part name from the
first matching rule in `rules`, close every cut face with the dark cut material, put each part's origin at its
pivot, hang it under its parent, rotate the model about Z by `rotate_z_deg` so the front ends up on +X, and
export a GLB. Target axes: +X front, +Y up, +Z right (glTF). An existing target file is never touched.

Parts file fields (strings are Python expressions over `consts`; trusted local files only, no untrusted input):
  name              model name, also the name of the root node
  triangles         thinning target (number) or null for no thinning
  mode              "faces" (default) or "loose"
  rotate_z_deg      turn about Z in the source axes (default 0); use -90 when the source front is +Y,
                    +90 when it is -Y, 0 when it is already +X
  consts            {NAME: number} names to use in expressions below
  cuts              [{"axis": "x"|"y"|"z", "at": value, "x": [lo, hi], "y": [lo, hi], "z": [lo, hi]}]; the
                    ranges limit which faces are cut (default: all)
  rules             [{"part": "name" or "candle_{bin_of(x, (0.04, 0.0))}", "when": "expression"}]; first match wins.
                    Variables: x y z (face center, or island bounding box center in loose mode), r = hypot(x, y),
                    lo, hi (island bounds, loose mode), polys (island face count, loose mode), quadrant(x, y),
                    bin_of(v, edges), plus consts, math
  default           part name for faces that match no rule
  parts             [{"name", "parent", "pivot", "role"}] parents before children. pivot = [x, y, z] in source
                    axes (numbers or expressions), or "top", "bottom", "center" of the part's own mesh. A part
                    without a rule match and with "empty": true becomes an empty node (root, groups).
                    role = wheel, arm, antenna, hang, flame, door, turret, body, root (used by clips.py),
                    plus the soft roles rope, sack, canopy, hose, sling (simulated by a runtime, no clip).
                    The role is written to the node as glTF extras.
"""
import json
import math
import os
import re
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

CUT_COLOUR = (0.012, 0.010, 0.009, 1)


def quadrant(x, y):
    """1 front right, 2 front left, 3 back left, 4 back right (front = +Y, right = +X in source axes)."""
    if y >= 0:
        return 1 if x >= 0 else 2
    return 4 if x >= 0 else 3


def bin_of(v, edges):
    """Number 1.. counted from high to low: the first edge that v lies above."""
    for i, edge in enumerate(edges):
        if v > edge:
            return i + 1
    return len(edges) + 1


def load_spec(path):
    with open(path, encoding='utf-8') as handle:
        spec = json.load(handle)
    spec.setdefault('mode', 'faces')
    spec.setdefault('rotate_z_deg', 0)
    spec.setdefault('consts', {})
    spec.setdefault('cuts', [])
    spec.setdefault('rules', [])
    return spec


def evaluate(expression, env):
    if isinstance(expression, (int, float)):
        return float(expression)
    return eval(expression, {'__builtins__': {}, 'math': math, 'abs': abs, 'min': min, 'max': max}, env)


def template(text, env):
    return re.sub(r'\{(.*?)\}', lambda m: str(evaluate(m.group(1), env)), text)


def cut(bm, point, normal, inside):
    """Splits only the faces along the plane whose center satisfies `inside`."""
    faces = [f for f in bm.faces if inside(f.calc_center_median())]
    edges = list({e for f in faces for e in f.edges})
    verts = list({v for f in faces for v in f.verts})
    bmesh.ops.bisect_plane(bm, geom=verts + edges + faces, plane_co=point, plane_no=normal)


def end_point(obj, kind):
    zs = [v.co.z for v in obj.data.vertices]
    if kind == 'center':
        pts = [v.co for v in obj.data.vertices]
        lo = [min(p[k] for p in pts) for k in range(3)]
        hi = [max(p[k] for p in pts) for k in range(3)]
        return tuple((lo[k] + hi[k]) / 2 for k in range(3))
    edge = max(zs) if kind == 'top' else min(zs)
    near = [v.co for v in obj.data.vertices if abs(v.co.z - edge) < 0.005]
    return (sum(p.x for p in near) / len(near), sum(p.y for p in near) / len(near), edge)


def islands(bm):
    """Face index -> island number, faces joined through shared vertices."""
    seen, label = {}, 0
    by_vert = {}
    for f in bm.faces:
        for v in f.verts:
            by_vert.setdefault(v.index, []).append(f)
    for f in bm.faces:
        if f.index in seen:
            continue
        stack = [f]
        seen[f.index] = label
        while stack:
            cur = stack.pop()
            for v in cur.verts:
                for nb in by_vert[v.index]:
                    if nb.index not in seen:
                        seen[nb.index] = label
                        stack.append(nb)
        label += 1
    return seen


def main():
    spec_path, src, dst = sys.argv[sys.argv.index('--') + 1:]
    spec = load_spec(spec_path)
    if os.path.exists(dst):
        sys.exit(f'Target exists, choose a new name: {dst}')
    consts = {k: float(v) for k, v in spec['consts'].items()}
    env0 = dict(consts, math=math, quadrant=quadrant, bin_of=bin_of)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    ext = src.lower().rsplit('.', 1)[-1]
    if ext in ('glb', 'gltf'):
        bpy.ops.import_scene.gltf(filepath=src)
    elif ext == 'fbx':
        bpy.ops.import_scene.fbx(filepath=src)
    elif ext == 'obj':
        bpy.ops.wm.obj_import(filepath=src)
    elif ext == 'stl':
        bpy.ops.wm.stl_import(filepath=src)
    elif ext == 'ply':
        bpy.ops.wm.ply_import(filepath=src)
    elif ext in ('usd', 'usda', 'usdc', 'usdz'):
        bpy.ops.wm.usd_import(filepath=src)
    else:
        sys.exit(f'Unsupported input type: {ext}')
    scene = bpy.context.scene
    meshes = [o for o in scene.objects if o.type == 'MESH']
    if not meshes:
        sys.exit('No mesh in the source')
    bpy.ops.object.select_all(action='DESELECT')
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    for o in meshes:
        bpy.context.view_layer.objects.active = o
        bpy.ops.object.parent_clear(type='CLEAR_KEEP_TRANSFORM')
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    if len(meshes) > 1:
        bpy.ops.object.join()
    mesh = bpy.context.view_layer.objects.active
    for o in list(scene.objects):
        if o is not mesh:
            bpy.data.objects.remove(o)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.remove_doubles(threshold=1e-5)
    bpy.ops.object.mode_set(mode='OBJECT')
    start_tris = sum(len(p.vertices) - 2 for p in mesh.data.polygons)
    if spec.get('triangles') and start_tris > spec['triangles']:
        modifier = mesh.modifiers.new('thin', 'DECIMATE')
        modifier.ratio = spec['triangles'] / len(mesh.data.polygons)
        bpy.ops.object.modifier_apply(modifier=modifier.name)

    dark = bpy.data.materials.new('cut')
    dark.use_nodes = True
    shader = dark.node_tree.nodes['Principled BSDF']
    shader.inputs['Base Color'].default_value = CUT_COLOUR
    shader.inputs['Roughness'].default_value = 0.8
    shader.inputs['Metallic'].default_value = 0.3
    dark.diffuse_color = CUT_COLOUR
    mesh.data.materials.append(dark)

    bm = bmesh.new()
    bm.from_mesh(mesh.data)
    axes = {'x': 0, 'y': 1, 'z': 2}
    for item in spec['cuts']:
        axis = axes[item['axis']]
        point = Vector((0, 0, 0))
        point[axis] = evaluate(item['at'], env0)
        normal = Vector((0, 0, 0))
        normal[axis] = 1
        box = [[evaluate(v, env0) for v in item[a]] if a in item else (-1e9, 1e9) for a in 'xyz']
        cut(bm, point, normal, lambda c, box=box: all(box[k][0] < c[k] < box[k][1] for k in range(3)))
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.faces.ensure_lookup_table()
    bm.faces.index_update()
    bm.verts.index_update()

    def name_for(env):
        for rule in spec['rules']:
            if evaluate(rule['when'], env):
                return template(rule['part'], env)
        return spec['default']

    layer = bm.faces.layers.int.new('teil')
    names, index = [], {}

    def tag(face, name):
        if name not in index:
            index[name] = len(names)
            names.append(name)
        face[layer] = index[name]

    if spec['mode'] == 'loose':
        group = islands(bm)
        boxes = {}
        for face in bm.faces:
            b = boxes.setdefault(group[face.index], [Vector((1e9,) * 3), Vector((-1e9,) * 3), 0])
            for v in face.verts:
                b[0] = Vector(map(min, b[0], v.co))
                b[1] = Vector(map(max, b[1], v.co))
            b[2] += 1
        label = {}
        for number, (lo, hi, polys) in boxes.items():
            c = (lo + hi) / 2
            env = dict(env0, x=c.x, y=c.y, z=c.z, r=math.hypot(c.x, c.y), lo=lo, hi=hi, polys=polys,
                       wx=hi.x - lo.x, wy=hi.y - lo.y, wz=hi.z - lo.z)
            label[number] = name_for(env)
        for face in bm.faces:
            tag(face, label[group[face.index]])
    else:
        for face in bm.faces:
            c = face.calc_center_median()
            tag(face, name_for(dict(env0, x=c.x, y=c.y, z=c.z, r=math.hypot(c.x, c.y))))

    objects = {}
    for i, name in enumerate(names):
        part = bm.copy()
        marker = part.faces.layers.int['teil']
        bmesh.ops.delete(part, geom=[f for f in part.faces if f[marker] != i], context='FACES')
        before = set(part.faces)
        rim = [e for e in part.edges if e.is_boundary]
        if rim:
            bmesh.ops.holes_fill(part, edges=rim, sides=0)
        for face in part.faces:
            if face not in before:
                face.material_index = 1
                face.smooth = False
        data = bpy.data.meshes.new(name)
        for material in mesh.data.materials:
            data.materials.append(material)
        part.to_mesh(data)
        part.free()
        o = bpy.data.objects.new(name, data)
        scene.collection.objects.link(o)
        objects[name] = o
    bm.free()
    bpy.data.objects.remove(mesh)

    listed = {p['name']: p for p in spec['parts']}
    empties = {n for n, p in listed.items() if p.get('empty')}
    missing = sorted(set(listed) - set(objects) - empties)
    extra = sorted(set(objects) - set(listed))
    if missing or extra:
        sys.exit(f'Parts list does not match the cut. Missing: {missing}, unexpected: {extra}')

    tree = {}
    for p in spec['parts']:
        pivot = p['pivot']
        if isinstance(pivot, str):
            pivot = end_point(objects[p['name']], pivot)
        else:
            pivot = tuple(evaluate(v, env0) for v in pivot)
        tree[p['name']] = (p.get('parent'), pivot)

    turn = Matrix.Rotation(math.radians(spec['rotate_z_deg']), 4, 'Z')
    for name, (parent, pivot) in tree.items():
        tree[name] = (parent, tuple(turn @ Vector(pivot)))
    for p in spec['parts']:
        if p['name'] in empties:
            o = bpy.data.objects.new(p['name'], None)
            scene.collection.objects.link(o)
            objects[p['name']] = o
    for name, (parent, pivot) in tree.items():
        o, pivot = objects[name], Vector(pivot)
        if o.type == 'MESH':
            o.data.transform(Matrix.Translation(-pivot) @ turn)
        if parent:
            o.parent = objects[parent]
            o.location = pivot - Vector(tree[parent][1])
        else:
            o.location = pivot

    for p in spec['parts']:
        # The role travels with the node (glTF extras), so a runtime can find soft parts without a name list.
        if p.get('role'):
            objects[p['name']]['role'] = p['role']
    bpy.ops.export_scene.gltf(filepath=dst, export_format='GLB', export_image_format='JPEG', export_image_quality=88, export_extras=True)
    total = 0
    for name, (parent, pivot) in tree.items():
        o = objects[name]
        tris = sum(len(p.vertices) - 2 for p in o.data.polygons) if o.type == 'MESH' else 0
        total += tris
        print('OBJ', name, parent or '-', [round(v, 3) for v in pivot], tris)
    print('TOTAL', len(tree), total, 'BYTES', os.path.getsize(dst))


main()
