"""Cut a one-piece mesh (for example a Tripo GLB) into movable parts, driven by a parts file.

blender -b --factory-startup --python-exit-code 1 -P teile_schnitt.py -- <parts.teile.json> <source.glb> <target.glb>

All position values live in the parts file (`<name>.teile.json`), never in this script. Steps: import and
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
  islands           true = islands first (mode "faces" only): split the dense source into its loose islands,
                    thin each island on its own, and give every face its island's numbers for the rules:
                    iid, ix iy iz (island bounding box center), ilo, ihi (bounds), ipolys (dense face count),
                    iwx iwy iwz (island size). Use it when thinning the whole mesh welds touching parts.
  consts            {NAME: number} names to use in expressions below
  cuts              [{"axis": "x"|"y"|"z", "at": value, "x": [lo, hi], "y": [lo, hi], "z": [lo, hi]}]; the
                    ranges limit which faces are cut (default: all)
  rules             [{"part": "name" or "kerze_{bin_of(x, (0.04, 0.0))}", "when": "expression"}]; first match wins.
                    Variables: x y z (face center, or island bounding box center in loose mode), r = hypot(x, y),
                    lo, hi (island bounds, loose mode), polys (island face count, loose mode), quadrant(x, y),
                    bin_of(v, edges), plus consts, math
  default           part name for faces that match no rule
  parts             [{"name", "parent", "pivot", "role"}] parents before children. pivot = [x, y, z] in source
                    axes (numbers or expressions), or "top", "bottom", "center" of the part's own mesh. A part
                    without a rule match and with "empty": true becomes an empty node (root, groups).
                    role = wheel, arm, antenna, hang, flame, door, turret, body, root (used by teile_clips.py),
                    plus the soft roles rope, sack, canopy, hose, sling (simulated at runtime by src/proto/weich/chopshop.ts, no clip).
                    The role is written to the node as glTF extras.
                    frame_z_deg (optional, leaf parts only) = the part's own axis frame turned about Z by this angle
                    in the output axes: the shape stays, but the node's local X now points that way, so a clip spin
                    about X turns about the tilted axis (a propeller whose shaft is not along the front).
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


def cut(bm, point, normal, inside, box=None):
    """Splits the faces along the plane whose center satisfies `inside`; with `box` every face whose bounds
    overlap the box is split, so a long thin triangle that crosses the plane is never left whole (an unsplit
    one is tagged by its center alone and leaves a ragged part border that the cap fill turns into tears)."""
    if box is None:
        faces = [f for f in bm.faces if inside(f.calc_center_median())]
    else:
        faces = []
        for f in bm.faces:
            co = [v.co for v in f.verts]
            if all(min(c[k] for c in co) < box[k][1] and max(c[k] for c in co) > box[k][0] for k in range(3)):
                faces.append(f)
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


def split_and_thin(mesh, target):
    """Islands first: split the dense mesh into its loose islands before anything merges them, note each
    island's bounds and face count, thin every island on its own (so thinning cannot weld islands together)
    and join them again with the island number kept as the face attribute 'insel'.
    Returns the joined mesh object and {island number: (lo, hi, dense face count)}."""
    scene = bpy.context.scene
    bpy.ops.object.select_all(action='DESELECT')
    mesh.select_set(True)
    bpy.context.view_layer.objects.active = mesh
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.separate(type='LOOSE')
    bpy.ops.object.mode_set(mode='OBJECT')
    parts = [o for o in scene.objects if o.type == 'MESH']
    total = sum(len(o.data.polygons) for o in parts)
    ratio = target / total if target and total > target else 1.0
    info = {}
    for number, o in enumerate(parts):
        pts = [v.co.copy() for v in o.data.vertices]
        lo = Vector(tuple(min(p[k] for p in pts) for k in range(3)))
        hi = Vector(tuple(max(p[k] for p in pts) for k in range(3)))
        polys = len(o.data.polygons)
        info[number] = (lo, hi, polys)
        if ratio < 1.0 and polys > 300:
            bpy.ops.object.select_all(action='DESELECT')
            o.select_set(True)
            bpy.context.view_layer.objects.active = o
            modifier = o.modifiers.new('thin', 'DECIMATE')
            modifier.ratio = min(1.0, max(ratio, 300 / polys))
            bpy.ops.object.modifier_apply(modifier=modifier.name)
        attribute = o.data.attributes.new('insel', 'INT', 'FACE')
        attribute.data.foreach_set('value', [number] * len(o.data.polygons))
    bpy.ops.object.select_all(action='DESELECT')
    for o in parts:
        o.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    if len(parts) > 1:
        bpy.ops.object.join()
    return bpy.context.view_layer.objects.active, info


def texture_colour(mesh):
    """Mean color of the base-color texture without its near-black and near-transparent pixels, a little
    darker: a plain color for cut faces that sits in the neighboring wood or stone."""
    import numpy
    image = None
    for material in mesh.data.materials:
        if material and material.use_nodes:
            for node in material.node_tree.nodes:
                if node.type == 'TEX_IMAGE' and node.image:
                    image = node.image
                    break
        if image:
            break
    if image is None:
        return CUT_COLOUR
    w, h = image.size
    pixels = numpy.empty(w * h * 4, dtype=numpy.float32)
    image.pixels.foreach_get(pixels)
    pixels = pixels.reshape(-1, 4)[::7]
    keep = pixels[(pixels[:, :3].max(axis=1) > 0.05) & (pixels[:, 3] > 0.5)]
    mean = keep[:, :3].mean(axis=0) * 0.8
    return (float(mean[0]), float(mean[1]), float(mean[2]), 1.0)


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
    isle = {}
    if spec.get('islands'):
        mesh, isle = split_and_thin(mesh, spec.get('triangles'))
        for number, (lo, hi, polys) in sorted(isle.items(), key=lambda kv: -kv[1][2]):
            print('ISLAND %d polys %d lo (%.3f %.3f %.3f) hi (%.3f %.3f %.3f)' % (number, polys, *lo, *hi))
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.remove_doubles(threshold=1e-5)
    bpy.ops.object.mode_set(mode='OBJECT')
    start_tris = sum(len(p.vertices) - 2 for p in mesh.data.polygons)
    if not spec.get('islands') and spec.get('triangles') and start_tris > spec['triangles']:
        modifier = mesh.modifiers.new('thin', 'DECIMATE')
        modifier.ratio = spec['triangles'] / len(mesh.data.polygons)
        bpy.ops.object.modifier_apply(modifier=modifier.name)

    if spec.get('solidify'):
        # A generated building is a paper-thin open shell: cut as it is, the cut rims are huge ragged holes
        # and every cap is a giant n-gon that pokes through the surface (black tears). Give the shell a real
        # wall thickness first (inward, UVs copied, rim faces take the cut material at index 1).
        bm0 = bmesh.new()
        bm0.from_mesh(mesh.data)
        bmesh.ops.recalc_face_normals(bm0, faces=bm0.faces[:])
        bm0.to_mesh(mesh.data)
        bm0.free()
        modifier = mesh.modifiers.new('wall', 'SOLIDIFY')
        modifier.thickness = float(spec['solidify'])
        modifier.offset = -1.0
        modifier.use_rim = True
        modifier.material_offset_rim = 1
        bpy.context.view_layer.objects.active = mesh
        bpy.ops.object.modifier_apply(modifier=modifier.name)
        print('SOLIDIFIED', spec['solidify'], 'm,', len(mesh.data.polygons), 'faces')
    cap_colour = CUT_COLOUR
    if spec.get('cap_colour') == 'texture':
        cap_colour = texture_colour(mesh)
        print('CAP COLOUR', [round(c, 3) for c in cap_colour])
    dark = bpy.data.materials.new('cut')
    dark.use_nodes = True
    shader = dark.node_tree.nodes['Principled BSDF']
    shader.inputs['Base Color'].default_value = cap_colour
    shader.inputs['Roughness'].default_value = 0.8
    shader.inputs['Metallic'].default_value = 0.3
    dark.diffuse_color = cap_colour
    mesh.data.materials.append(dark)

    bm = bmesh.new()
    bm.from_mesh(mesh.data)
    axes = {'x': 0, 'y': 1, 'z': 2}
    for item in spec['cuts']:
        if 'normal' in item:
            # slanted plane: a point on it and its normal
            point = Vector([evaluate(v, env0) for v in item['point']])
            normal = Vector([evaluate(v, env0) for v in item['normal']])
        else:
            axis = axes[item['axis']]
            point = Vector((0, 0, 0))
            point[axis] = evaluate(item['at'], env0)
            normal = Vector((0, 0, 0))
            normal[axis] = 1
        box = [[evaluate(v, env0) for v in item[a]] if a in item else (-1e9, 1e9) for a in 'xyz']
        cut(bm, point, normal, lambda c, box=box: all(box[k][0] < c[k] < box[k][1] for k in range(3)), box if spec.get('overlap_cut') else None)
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
        mark = bm.faces.layers.int.get('insel') if isle else None
        for face in bm.faces:
            c = face.calc_center_median()
            env = dict(env0, x=c.x, y=c.y, z=c.z, r=math.hypot(c.x, c.y))
            if mark is not None:
                lo, hi, polys = isle[face[mark]]
                m = (lo + hi) / 2
                env.update(iid=face[mark], ix=m.x, iy=m.y, iz=m.z, ilo=lo, ihi=hi, ipolys=polys,
                           iwx=hi.x - lo.x, iwy=hi.y - lo.y, iwz=hi.z - lo.z)
            tag(face, name_for(env))

    objects = {}
    for i, name in enumerate(names):
        part = bm.copy()
        marker = part.faces.layers.int['teil']
        bmesh.ops.delete(part, geom=[f for f in part.faces if f[marker] != i], context='FACES')
        before = set(part.faces)
        rim = [e for e in part.edges if e.is_boundary]
        if rim and spec.get('caps', True):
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
        frame = float(listed[name].get('frame_z_deg', 0))
        if frame:
            # own axis frame: the node turns about Z, the mesh turns back, so the shape stays and a clip that
            # spins about the part's local X now spins about the turned axis (teile_clips.py keeps this rest rotation)
            assert o.type == 'MESH' and not any(q.get('parent') == name for q in spec['parts']), name
            o.data.transform(Matrix.Rotation(-math.radians(frame), 4, 'Z'))
            o.rotation_euler = (0.0, 0.0, math.radians(frame))

    for p in spec['parts']:
        # The role travels with the node (glTF extras), so runtimes such as src/proto/weich/chopshop.ts can find soft parts without a name list.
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
