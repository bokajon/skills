"""Per-part texture rebake: give every part of a cut GLB its own tightly packed UV layout and its own texture.

blender -b --factory-startup --python-exit-code 1 -P teile_rebake.py -- <in.glb> <new-out.glb> [--density 1.0] [--min 512] [--max 2048]
        [--eff 0.7] [--margin 6] [--sharpen 0] [--quality 90]

The source texture density (texels per model unit, measured per part) times --density sets how many texels a part
needs; the side is sqrt(area / eff) * density rounded to the nearest power of two between --min and --max. The old
UV layout is packed (islands only, no look change) into a new UV layer and the color is baked from the old
texture (emission bake, Cycles CPU) so nothing is repainted. Meant to run on a thinned part GLB that still carries
the 4K shared atlas (teile_ausduennen.py --tex 4096). Never overwrites: an existing target is refused.
"""
import math, os, sys
import bmesh, bpy

args = sys.argv[sys.argv.index('--') + 1:]
src, dst = args[0], args[1]
def opt(name, default, cast=float):
    return cast(args[args.index(name) + 1]) if name in args else default
density = opt('--density', 1.0); smin = opt('--min', 512, int); smax = opt('--max', 2048, int)
eff = opt('--eff', 0.7); margin = opt('--margin', 6, int); sharpen = opt('--sharpen', 0.0); quality = opt('--quality', 90, int)
if os.path.exists(dst):
    sys.exit(f'Target exists, choose a new name: {dst}')

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
scene = bpy.context.scene
scene.render.engine = 'CYCLES'
scene.cycles.device = 'CPU'
scene.cycles.samples = 1
scene.cycles.bake_type = 'EMIT'
scene.render.bake.margin = margin
scene.render.bake.use_clear = True

def src_image(mat):
    for n in mat.node_tree.nodes:
        if n.type == 'TEX_IMAGE' and n.image:
            return n.image
for o in [o for o in scene.objects if o.type == 'MESH']:
    me = o.data
    old_mat = o.active_material
    img = src_image(old_mat)
    if img is None:
        print('SKIP', o.name, 'no texture'); continue
    # density of the old layout (texels per model unit)
    bm = bmesh.new(); bm.from_mesh(me); bmesh.ops.triangulate(bm, faces=bm.faces)
    uv = bm.loops.layers.uv.active
    area = uva = 0.0
    for f in bm.faces:
        p = [o.matrix_world @ l.vert.co for l in f.loops]
        area += ((p[1] - p[0]).cross(p[2] - p[0])).length / 2
        u = [l[uv].uv for l in f.loops]
        uva += abs((u[1][0]-u[0][0])*(u[2][1]-u[0][1]) - (u[2][0]-u[0][0])*(u[1][1]-u[0][1])) / 2
    bm.free()
    dens = math.sqrt(uva * img.size[0] * img.size[1] / area)
    need = dens * density * math.sqrt(area / eff)
    side = int(min(smax, max(smin, 2 ** round(math.log2(max(need, 1))))))
    old_uv = me.uv_layers.active.name
    new_uv = me.uv_layers.new(name='bake')
    me.uv_layers.active = new_uv
    bpy.ops.object.select_all(action='DESELECT'); o.select_set(True); bpy.context.view_layer.objects.active = o
    bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.select_all(action='SELECT')
    bpy.ops.uv.pack_islands(rotate=False, margin=margin / side * 1.5)
    bpy.ops.object.mode_set(mode='OBJECT')
    # bake material: old texture through the old UV layer into emission
    mat = bpy.data.materials.new(o.name + '_bake'); mat.use_nodes = True
    nt = mat.node_tree; nt.nodes.clear()
    uvn = nt.nodes.new('ShaderNodeUVMap'); uvn.uv_map = old_uv
    tn = nt.nodes.new('ShaderNodeTexImage'); tn.image = img; tn.interpolation = 'Cubic'
    em = nt.nodes.new('ShaderNodeEmission'); out = nt.nodes.new('ShaderNodeOutputMaterial')
    nt.links.new(uvn.outputs[0], tn.inputs[0]); nt.links.new(tn.outputs[0], em.inputs[0]); nt.links.new(em.outputs[0], out.inputs[0])
    target = bpy.data.images.new(o.name + '_tex', side, side)
    target.colorspace_settings.name = 'sRGB'
    bn = nt.nodes.new('ShaderNodeTexImage'); bn.image = target; nt.nodes.active = bn
    me.materials.clear(); me.materials.append(mat)
    bpy.ops.object.bake(type='EMIT')
    if sharpen > 0:
        import numpy as np
        px = np.array(target.pixels[:], dtype=np.float32).reshape(side, side, 4)
        from numpy.fft import fft2
        k = np.zeros_like(px[..., :3])
        blur = px[..., :3].copy()
        blur[1:-1, 1:-1] = (px[:-2, 1:-1, :3] + px[2:, 1:-1, :3] + px[1:-1, :-2, :3] + px[1:-1, 2:, :3] + 4 * px[1:-1, 1:-1, :3]) / 8
        px[..., :3] = np.clip(px[..., :3] + sharpen * (px[..., :3] - blur), 0, 1)
        target.pixels.foreach_set(px.ravel()); 
    # final material like the glTF import: Principled with the new image, one UV layer
    me.uv_layers.remove(me.uv_layers[old_uv])
    fm = old_mat.copy(); fm.name = o.name + '_mat'
    for n in fm.node_tree.nodes:
        if n.type == 'TEX_IMAGE':
            n.image = target
    me.materials.clear(); me.materials.append(fm)
    print('REBAKE', o.name, 'density', round(dens, 1), 'side', side)
for im in bpy.data.images:
    if im.users == 0 or im.name.endswith('_tex') is False and im.size[0] > 0 and im.users == 0:
        pass
bpy.ops.export_scene.gltf(filepath=dst, export_format='GLB', export_image_format='JPEG', export_image_quality=quality, export_extras=True)
print('BYTES', os.path.getsize(dst))
