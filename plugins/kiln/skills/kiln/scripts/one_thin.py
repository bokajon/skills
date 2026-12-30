"""Game version of ONE asset (kind `one`): scale to the catalog height, pivot bottom-center, thin, keep the big texture.

blender -b --factory-startup --python-exit-code 1 -P one_thin.py -- <raw.glb> <new-target.glb> <height_m> <triangles> [--tex 4096] [--length <m>] [--report <json>] [--quality 92]

Imports the raw Tripo GLB, joins its meshes, welds vertices (glTF import splits them at UV seams), scales uniformly so the
height (Z) equals height_m, moves the origin to bottom-center, thins with one Decimate (collapse) to <triangles>, scales
the texture down only if larger than --tex, exports GLB (JPEG textures). --report writes a JSON with triangles before and
after, size in meters (and the length error against --length), texels per meter at the end. An existing target is refused.
"""
import json, math, os, sys
import bmesh, bpy
from mathutils import Vector
args = sys.argv[sys.argv.index('--') + 1:]


def opt(n, d, c=str):
    if n in args:
        i = args.index(n)
        v = c(args[i + 1])
        del args[i:i + 2]
        return v
    return d


tex = opt('--tex', 4096, int)
length = opt('--length', None, float)
report = opt('--report', None)
q = opt('--quality', 92, int)
src, dst, height, tris = args[0], args[1], float(args[2]), int(args[3])
if os.path.exists(dst):
    sys.exit(f'Target exists, choose a new name: {dst}')
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
bpy.ops.object.select_all(action='DESELECT')
for o in meshes:
    o.select_set(True)
bpy.context.view_layer.objects.active = meshes[0]
if len(meshes) > 1:
    bpy.ops.object.join()
o = bpy.context.view_layer.objects.active
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
bm = bmesh.new()
bm.from_mesh(o.data)
bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
bm.to_mesh(o.data)
bm.free()
before = sum(len(p.vertices) - 2 for p in o.data.polygons)
cs = [Vector(c) for c in o.bound_box]
lo = Vector(min(c[i] for c in cs) for i in range(3))
hi = Vector(max(c[i] for c in cs) for i in range(3))
f = height / (hi.z - lo.z)
base = Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z))
for v in o.data.vertices:
    v.co = (v.co - base) * f
o.data.update()
if before > tris:
    m = o.modifiers.new('thin', 'DECIMATE')
    m.ratio = tris / before
    bpy.ops.object.modifier_apply(modifier=m.name)
after = sum(len(p.vertices) - 2 for p in o.data.polygons)
cs = [Vector(c) for c in o.bound_box]
size = [round(max(c[i] for c in cs) - min(c[i] for c in cs), 3) for i in range(3)]
bm = bmesh.new()
bm.from_mesh(o.data)
bmesh.ops.triangulate(bm, faces=bm.faces)
uv = bm.loops.layers.uv.active
area = uva = 0.0
for fc in bm.faces:
    p = [l.vert.co for l in fc.loops]
    area += ((p[1] - p[0]).cross(p[2] - p[0])).length / 2
    u = [l[uv].uv for l in fc.loops]
    uva += abs((u[1][0] - u[0][0]) * (u[2][1] - u[0][1]) - (u[2][0] - u[0][0]) * (u[1][1] - u[0][1])) / 2
bm.free()
for img in bpy.data.images:
    if img.size[0] > tex or img.size[1] > tex:
        img.scale(min(img.size[0], tex), min(img.size[1], tex))
side = max((i.size[0] for i in bpy.data.images), default=0)
texels = math.sqrt(uva * side * side / area) if area else None
bpy.ops.export_scene.gltf(filepath=dst, export_format='GLB', export_image_format='JPEG', export_image_quality=q, export_extras=True)
res = {'triangles_before': before, 'triangles_after': after, 'scale_factor': round(f, 4), 'size_m_xyz': size,
       'height_expected': height, 'length_expected': length, 'surface_m2': round(area, 2), 'uv_share': round(uva, 3),
       'texture_px': side, 'texels_per_m': round(texels, 1) if texels else None, 'bytes': os.path.getsize(dst)}
if length:
    res['length_error_pct'] = round(100 * (max(size[0], size[1]) - length) / length, 1)
print('ONE', json.dumps(res))
if report:
    json.dump(res, open(report, 'w'), indent=1)
