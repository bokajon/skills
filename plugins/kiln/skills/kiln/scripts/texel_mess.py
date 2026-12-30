"""Texel density per mesh object of a GLB.
blender -b --factory-startup --python-exit-code 1 -P texel_mess.py -- <in.glb> <out.json>
Per object: world surface area (m2), UV area share (0..1, UVs wrapped into tile), image size, texels per meter
= sqrt(uv_share * W * H / area). Also the image sizes found in the file."""
import json, math, sys
import bpy, bmesh
src, out = sys.argv[sys.argv.index('--') + 1:][:2]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
res = []
for o in bpy.context.scene.objects:
    if o.type != 'MESH':
        continue
    me = o.data
    mw = o.matrix_world
    bm = bmesh.new(); bm.from_mesh(me); bmesh.ops.triangulate(bm, faces=bm.faces)
    uv = bm.loops.layers.uv.active
    area = 0.0; uva = 0.0
    for f in bm.faces:
        p = [mw @ l.vert.co for l in f.loops]
        area += ((p[1]-p[0]).cross(p[2]-p[0])).length / 2
        if uv:
            u = [l[uv].uv for l in f.loops]
            uva += abs((u[1][0]-u[0][0])*(u[2][1]-u[0][1]) - (u[2][0]-u[0][0])*(u[1][1]-u[0][1])) / 2
    tex = None
    for s in o.material_slots:
        if s.material and s.material.use_nodes:
            for n in s.material.node_tree.nodes:
                if n.type == 'TEX_IMAGE' and n.image:
                    tex = tuple(n.image.size); break
    texels = None
    if tex and area > 0 and uva > 0:
        texels = math.sqrt(uva * tex[0] * tex[1] / area)
    res.append({'name': o.name, 'tris': len(bm.faces), 'area_m2': round(area, 4), 'uv_share': round(uva, 5),
                'tex': tex, 'texels_per_m': round(texels, 1) if texels else None})
    bm.free()
imgs = [{'name': i.name, 'size': tuple(i.size)} for i in bpy.data.images]
json.dump({'file': src, 'objects': res, 'images': imgs}, open(out, 'w'), indent=1)
print('DONE', len(res))
