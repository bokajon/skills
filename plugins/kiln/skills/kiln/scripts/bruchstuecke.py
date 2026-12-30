"""Break a closed wall or plank module into 5-15 fragments (Voronoi cells), cut faces in one plain color.

blender -b --factory-startup --python-exit-code 1 -P bruchstuecke.py -- <in.glb | --demo> <out.glb> [count=9] [seed=1] [--cap-colour r,g,b]

Seeds are random points inside the bounds, biased toward one impact point (denser seeds near it, so a hit
makes small chips there and big slabs farther away). Each fragment = the mesh cut by the bisector planes to
every other seed (bmesh.ops.bisect_plane) and capped with one flat face per cut loop. The module must be a
closed solid (a Tripo module is a shell: add wall thickness first, see teile_schnitt.py 'solidify').
Cap color: by default the mean of the base-color texture, a bit darker (plain, sits in the wood).
Nodes: frag_00 ... frag_NN, each with its origin at its own center so a game can throw it. An existing target
is refused. --demo builds a 2.0 x 0.2 x 2.4 m plank wall with a procedural plank texture to test with.
"""
import math, os, random, sys

import bmesh
import bpy
import numpy
from mathutils import Vector

args = sys.argv[sys.argv.index('--') + 1:]
cap = None
if '--cap-colour' in args:
    i = args.index('--cap-colour')
    cap = tuple(float(v) for v in args[i + 1].split(','))
    del args[i:i + 2]
src, dst = args[0], args[1]
count = int(args[2]) if len(args) > 2 else 9
seed = int(args[3]) if len(args) > 3 else 1
if os.path.exists(dst):
    sys.exit(f'Target exists, choose a new name: {dst}')
rnd = random.Random(seed)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene


def demo_wall():
    w, h = 1024, 1024
    pix = numpy.zeros((h, w, 4), dtype=numpy.float32)
    pix[..., 3] = 1
    for k in range(10):
        y0, y1 = k * h // 10, (k + 1) * h // 10
        tone = 0.30 + 0.08 * rnd.random()
        for x in range(w):
            grain = 0.04 * math.sin(x * 0.05 + k * 3) + 0.02 * rnd.random()
            pix[y0:y1, x, :3] = (tone + grain, 0.62 * (tone + grain), 0.40 * (tone + grain))
        pix[y1 - 4:y1, :, :3] = 0.05
    img = bpy.data.images.new('planks', w, h)
    img.pixels.foreach_set(pix.ravel())
    mat = bpy.data.materials.new('wood')
    mat.use_nodes = True
    node = mat.node_tree.nodes.new('ShaderNodeTexImage')
    node.image = img
    mat.node_tree.links.new(node.outputs['Color'], mat.node_tree.nodes['Principled BSDF'].inputs['Base Color'])
    bpy.ops.mesh.primitive_cube_add(size=1)
    o = bpy.context.active_object
    o.scale = (2.0, 0.2, 2.4)
    bpy.ops.object.transform_apply(scale=True)
    o.data.materials.append(mat)
    uv = o.data.uv_layers.active.data
    for poly in o.data.polygons:
        for li in poly.loop_indices:
            co = o.data.vertices[o.data.loops[li].vertex_index].co
            uv[li].uv = ((co.x + 1.0) / 2.0, (co.z + 1.2) / 2.4)
    return o


if src == '--demo':
    mesh = demo_wall()
else:
    bpy.ops.import_scene.gltf(filepath=src)
    ms = [o for o in scene.objects if o.type == 'MESH']
    bpy.ops.object.select_all(action='DESELECT')
    for o in ms:
        o.select_set(True)
    bpy.context.view_layer.objects.active = ms[0]
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    if len(ms) > 1:
        bpy.ops.object.join()
    mesh = bpy.context.view_layer.objects.active

pts = [v.co.copy() for v in mesh.data.vertices]
lo = Vector(tuple(min(p[k] for p in pts) for k in range(3)))
hi = Vector(tuple(max(p[k] for p in pts) for k in range(3)))
size = hi - lo
# one impact point on the broad face; seeds closer to it are denser
impact = Vector((lo.x + size.x * rnd.uniform(0.3, 0.7), (lo.y + hi.y) / 2, lo.z + size.z * rnd.uniform(0.35, 0.75)))
seeds = []
for _ in range(count):
    t = rnd.random() ** 1.6
    spread = Vector((size.x, size.y, size.z)) * (0.12 + 0.5 * t)
    p = Vector((impact.x + rnd.uniform(-1, 1) * spread.x, lo.y + rnd.random() * size.y, impact.z + rnd.uniform(-1, 1) * spread.z))
    seeds.append(Vector(tuple(min(max(p[k], lo[k] + 0.02 * size[k]), hi[k] - 0.02 * size[k]) for k in range(3))))

if cap is None:
    image = None
    for m in mesh.data.materials:
        if m and m.use_nodes:
            for n in m.node_tree.nodes:
                if n.type == 'TEX_IMAGE' and n.image:
                    image = n.image
    if image is None:
        cap = (0.12, 0.09, 0.07)
    else:
        a = numpy.empty(image.size[0] * image.size[1] * 4, dtype=numpy.float32)
        image.pixels.foreach_get(a)
        a = a.reshape(-1, 4)[::5]
        a = a[(a[:, :3].max(axis=1) > 0.05) & (a[:, 3] > 0.5)]
        mean = a[:, :3].mean(axis=0) * 0.8
        cap = tuple(float(v) for v in mean)
mat_cap = bpy.data.materials.new('bruch')
mat_cap.use_nodes = True
mat_cap.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (*cap, 1)
mat_cap.node_tree.nodes['Principled BSDF'].inputs['Roughness'].default_value = 0.85
mat_cap.diffuse_color = (*cap, 1)
mesh.data.materials.append(mat_cap)
cap_index = len(mesh.data.materials) - 1

out = []
for i, s in enumerate(seeds):
    bm = bmesh.new()
    bm.from_mesh(mesh.data)
    for j, t in enumerate(seeds):
        if i == j:
            continue
        mid = (s + t) / 2
        normal = (t - s).normalized()
        geom = bm.verts[:] + bm.edges[:] + bm.faces[:]
        res = bmesh.ops.bisect_plane(bm, geom=geom, plane_co=mid, plane_no=normal, clear_outer=True, clear_inner=False)
        # keep the new cut edges and close them with one face per loop
        cut = [e for e in res['geom_cut'] if isinstance(e, bmesh.types.BMEdge)]
        before = set(bm.faces)
        if cut:
            bmesh.ops.holes_fill(bm, edges=[e for e in bm.edges if e.is_boundary], sides=0)
        for f in bm.faces:
            if f not in before:
                f.material_index = cap_index
                f.smooth = False
    if not bm.faces:
        bm.free()
        continue
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    data = bpy.data.meshes.new('frag_%02d' % i)
    for m in mesh.data.materials:
        data.materials.append(m)
    bm.to_mesh(data)
    bm.free()
    o = bpy.data.objects.new('frag_%02d' % i, data)
    scene.collection.objects.link(o)
    ctr = sum((v.co for v in data.vertices), Vector()) / max(1, len(data.vertices))
    data.transform(__import__('mathutils').Matrix.Translation(-ctr))
    o.location = ctr
    out.append(o)
bpy.data.objects.remove(mesh)
for o in out:
    print('FRAG', o.name, len(o.data.polygons), 'faces', tuple(round(v, 3) for v in o.location))
bpy.ops.export_scene.gltf(filepath=dst, export_format='GLB', export_image_format='JPEG', export_extras=True)
print('FRAGMENTS', len(out), 'BYTES', os.path.getsize(dst), 'CAP', [round(c, 3) for c in cap])
