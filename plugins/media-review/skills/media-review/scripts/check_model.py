"""Measure 3D model files, so a requirement is checked on the result and not on the prompt.

Usage: python -I scripts/check_model.py FILE [FILE ...]
           [--max-triangles N] [--height-m X] [--origin-floor] [--normals]
           [--manifold] [--max-texture WxH]

Without options it only prints what it measured. Each option is a requirement and
gets one line: PASS, FAIL or NOT MEASURED.

Exit code: 0 = every requested check passed, 1 = at least one failed,
2 = wrong usage or a file that is not a readable GLB, glTF, FBX, OBJ or STL model,
3 = nothing failed, but at least one requested check could not be measured.

The measuring is done by Blender, which this script starts itself in the background
(-b --factory-startup). Blender is taken from the environment variable CHOP_BLENDER,
else `blender` on the PATH, else the usual install folders. Without Blender every
requested check is NOT MEASURED, never guessed.

The checks:
  --max-triangles N   triangle count of all meshes together (n-gons count as the triangles they split into)
  --height-m X        height of the model along the up axis (Z in Blender, what glTF Y-up files become),
                      within 2 percent. It is read in model units and assumed to be meters (always true
                      for glTF). OBJ and STL carry no unit, so for them this is only as good as that assumption.
  --origin-floor      the lowest point of the model sits at height 0, within 1 percent of the model height
  --normals           no flipped faces: no pair of neighboring faces winds against each other, and no closed
                      shell has a negative volume (turned inside out)
  --manifold          no holes: after merging vertices closer than 0.00001 no mesh has an edge with a single
                      face (open edge) or with more than two faces
  --max-texture WxH   no texture image is wider than W or taller than H

Passing these does not replace looking at the model: render it from the front, side and back and view the
images. A closed, correctly wound mesh can still be the wrong shape.
"""

import argparse
import glob
import json
import os
import shutil
import string
import subprocess
import sys

MARK = "CHECK_MODEL_JSON "
EXTENSIONS = (".glb", ".gltf", ".fbx", ".obj", ".stl")
HEIGHT_TOLERANCE = 0.02
FLOOR_TOLERANCE = 0.01
MERGE_DIST = 1e-5

try:
    import bpy  # only importable inside Blender
except ImportError:
    bpy = None


# ---------------------------------------------------------------- inside Blender

def count_flipped_shells(bm):
    """Use a separate local origin and signed volume for each closed shell."""
    unseen = set(bm.faces)
    flipped = 0
    while unseen:
        stack = [unseen.pop()]
        origin = stack[0].verts[0].co.copy()
        volume6 = 0.0
        closed = True
        while stack:
            face = stack.pop()
            for edge in face.edges:
                if not edge.is_manifold or not edge.is_contiguous:
                    closed = False
                for other in edge.link_faces:
                    if other in unseen:
                        unseen.remove(other)
                        stack.append(other)
            points = [v.co - origin for v in face.verts]
            for i in range(1, len(points) - 1):
                volume6 += points[0].dot(points[i].cross(points[i + 1]))
        if closed and volume6 < 0:
            flipped += 1
    return flipped


def import_model(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=path)
    elif ext == ".fbx":
        op = getattr(bpy.ops.wm, "fbx_import", None) or bpy.ops.import_scene.fbx
        op(filepath=path)
    elif ext == ".obj":
        op = getattr(bpy.ops.wm, "obj_import", None) or bpy.ops.import_scene.obj
        op(filepath=path)
    else:
        op = getattr(bpy.ops.wm, "stl_import", None) or bpy.ops.import_mesh.stl
        op(filepath=path)


def measure_in_blender(path):
    import bmesh
    from mathutils import Vector

    bpy.ops.wm.read_factory_settings(use_empty=True)
    try:
        import_model(path)
    except Exception as e:
        return {"error": "Blender could not import it (%s)" % str(e).strip().splitlines()[-1][:120]}
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if not meshes:
        return {"error": "the file holds no mesh"}
    bpy.context.view_layer.update()

    triangles = 0
    low = Vector((1e30, 1e30, 1e30))
    high = Vector((-1e30, -1e30, -1e30))
    open_edges = bad_edges = inconsistent = flipped_shells = 0
    for o in meshes:
        bm = bmesh.new()
        bm.from_mesh(o.data)
        bm.transform(o.matrix_world)
        triangles += sum(len(p.vertices) - 2 for p in o.data.polygons)
        for v in bm.verts:
            for k in range(3):
                low[k] = min(low[k], v.co[k])
                high[k] = max(high[k], v.co[k])
        bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=MERGE_DIST)
        o_open = o_bad = o_inc = 0
        for e in bm.edges:
            n = len(e.link_faces)
            if n < 2:
                o_open += 1
            elif n > 2:
                o_bad += 1
            else:
                l1, l2 = e.link_loops[0], e.link_loops[1]
                if l1.vert == l2.vert:
                    o_inc += 1
        open_edges += o_open
        bad_edges += o_bad
        inconsistent += o_inc
        flipped_shells += count_flipped_shells(bm)
        bm.free()

    tex = []
    for img in bpy.data.images:
        if img.users and img.name not in ("Render Result", "Viewer Node"):
            try:
                w, h = img.size[0], img.size[1]
            except Exception:
                continue
            if w and h:
                tex.append([img.name, w, h])
    return {
        "triangles": triangles,
        "meshes": len(meshes),
        "height": high[2] - low[2],
        "low_z": low[2],
        "size": [high[k] - low[k] for k in range(3)],
        "open_edges": open_edges,
        "bad_edges": bad_edges,
        "inconsistent_edges": inconsistent,
        "flipped_shells": flipped_shells,
        "textures": tex,
    }


def blender_main():
    args = sys.argv[sys.argv.index("--") + 1:]
    print(MARK + json.dumps(measure_in_blender(args[0])))


# ---------------------------------------------------------------- outside Blender

def find_blender():
    env = os.environ.get("CHOP_BLENDER")
    if env:
        return env if os.path.isfile(env) else None
    found = shutil.which("blender")
    if found:
        return found
    patterns = [
        os.path.join(os.environ.get("ProgramFiles", ""), "Blender Foundation", "Blender *", "blender.exe"),
        os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Steam", "steamapps", "common", "Blender", "blender.exe"),
        "/Applications/Blender.app/Contents/MacOS/Blender",
        "/usr/bin/blender", "/usr/local/bin/blender", "/snap/bin/blender",
        os.path.expanduser("~/blender*/blender"),
    ]
    if os.name == "nt":
        for letter in string.ascii_uppercase:
            patterns.append(letter + ":\\Program Files\\Blender Foundation\\Blender *\\blender.exe")
            patterns.append(letter + ":\\Program Files (x86)\\Steam\\steamapps\\common\\Blender\\blender.exe")
    for pattern in patterns:
        hits = sorted(glob.glob(pattern), key=lambda p: [int(t) if t.isdigit() else 0 for t in p.replace(".", " ").split()])
        if hits:
            return hits[-1]
    return None


def run_blender(blender, path):
    """Return (measurements, error)."""
    try:
        out = subprocess.run(
            [blender, "-b", "--factory-startup", "-P", os.path.abspath(__file__), "--", os.path.abspath(path)],
            capture_output=True, text=True, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, "Blender did not run (%s)" % type(e).__name__
    for text in out.stdout.splitlines():
        if text.startswith(MARK):
            data = json.loads(text[len(MARK):])
            if "error" in data:
                return None, data["error"]
            return data, None
    return None, "Blender gave no result (exit %d)" % out.returncode


def parse_pair(text, what):
    try:
        a, b = text.lower().split("x")
        a, b = int(a), int(b)
        if a <= 0 or b <= 0:
            raise ValueError
        return a, b
    except ValueError:
        sys.stderr.write("%s must look like 2048x2048, got %r\n" % (what, text))
        sys.exit(2)


def main(argv):
    ap = argparse.ArgumentParser(prog="check_model.py", add_help=True)
    ap.add_argument("files", nargs="+")
    ap.add_argument("--max-triangles", type=int)
    ap.add_argument("--height-m", type=float)
    ap.add_argument("--origin-floor", action="store_true")
    ap.add_argument("--normals", action="store_true")
    ap.add_argument("--manifold", action="store_true")
    ap.add_argument("--max-texture")
    args = ap.parse_args(argv)
    max_tex = parse_pair(args.max_texture, "--max-texture") if args.max_texture else None
    if args.height_m is not None and args.height_m <= 0:
        sys.stderr.write("--height-m must be above 0\n")
        return 2

    wanted = [n for n, on in (
        ("max-triangles", args.max_triangles is not None), ("height-m", args.height_m is not None),
        ("origin-floor", args.origin_floor), ("normals", args.normals),
        ("manifold", args.manifold), ("max-texture", max_tex is not None)) if on]

    blender = find_blender()
    failed = unmeasured = unreadable = 0

    def line(result, name, text):
        nonlocal failed, unmeasured
        if result == "FAIL":
            failed += 1
        elif result == "NOT MEASURED":
            unmeasured += 1
        print("  %-12s %-14s %s" % (result, name, text))

    for name in args.files:
        print("file: %s" % name)
        if not os.path.isfile(name):
            print("  unreadable: no such file")
            unreadable += 1
            continue
        if not name.lower().endswith(EXTENSIONS):
            print("  unreadable: not a GLB, glTF, FBX, OBJ or STL file")
            unreadable += 1
            continue
        try:
            with open(name, "rb") as f:
                head = f.read(4)
            size_bytes = os.path.getsize(name)
        except OSError as e:
            print("  unreadable: %s" % e.strerror)
            unreadable += 1
            continue
        if name.lower().endswith(".glb") and head != b"glTF":
            print("  unreadable: a .glb file without the glTF header")
            unreadable += 1
            continue
        print("  measured: %s, %d bytes" % (os.path.splitext(name)[1][1:].lower(), size_bytes))

        m, why = (None, "Blender not found: install it or set CHOP_BLENDER") if not blender else run_blender(blender, name)
        if m is None and blender and why.startswith(("Blender could not import", "the file holds no mesh")):
            print("  unreadable: %s" % why)
            unreadable += 1
            continue
        if m is None:
            print("  model: not measured (%s)" % why)
            for w in wanted:
                line("NOT MEASURED", w, why)
            continue

        print("  model: %d triangles in %d mesh(es), height %.4f, size %.4f x %.4f x %.4f, lowest point at %.4f"
              % ((m["triangles"], m["meshes"], m["height"]) + tuple(m["size"]) + (m["low_z"],)))
        print("  mesh: %d open edges, %d edges with more than 2 faces, %d edges wound against a neighbor, "
              "%d closed shell(s) turned inside out" % (m["open_edges"], m["bad_edges"], m["inconsistent_edges"], m["flipped_shells"]))
        print("  textures: " + (", ".join("%s %dx%d" % tuple(t) for t in m["textures"]) or "none"))

        if args.max_triangles is not None:
            line("PASS" if m["triangles"] <= args.max_triangles else "FAIL", "max-triangles",
                 "limit %d, measured %d" % (args.max_triangles, m["triangles"]))
        if args.height_m is not None:
            ok = abs(m["height"] - args.height_m) <= args.height_m * HEIGHT_TOLERANCE
            line("PASS" if ok else "FAIL", "height-m",
                 "wanted %.4f (+-2%%), measured %.4f" % (args.height_m, m["height"]))
        if args.origin_floor:
            tol = max(m["height"] * FLOOR_TOLERANCE, 1e-6)
            line("PASS" if abs(m["low_z"]) <= tol else "FAIL", "origin-floor",
                 "lowest point at %.4f, allowed +-%.4f" % (m["low_z"], tol))
        if args.normals:
            bad = m["inconsistent_edges"] + m["flipped_shells"]
            line("PASS" if bad == 0 else "FAIL", "normals",
                 "%d edges wound against a neighbor, %d shell(s) turned inside out" % (m["inconsistent_edges"], m["flipped_shells"]))
        if args.manifold:
            bad = m["open_edges"] + m["bad_edges"]
            line("PASS" if bad == 0 else "FAIL", "manifold",
                 "%d open edges, %d edges with more than 2 faces" % (m["open_edges"], m["bad_edges"]))
        if max_tex:
            over = [t for t in m["textures"] if t[1] > max_tex[0] or t[2] > max_tex[1]]
            if not m["textures"]:
                line("PASS", "max-texture", "no textures")
            else:
                line("FAIL" if over else "PASS", "max-texture",
                     "limit %dx%d, %s" % (max_tex + (("too large: " + ", ".join("%s %dx%d" % tuple(t) for t in over)) if over else "all within",)))

    print("summary: %d failed, %d not measured, %d unreadable" % (failed, unmeasured, unreadable))
    if unreadable:
        return 2
    if failed:
        return 1
    if unmeasured:
        return 3
    return 0


if __name__ == "__main__":
    if bpy is not None:
        blender_main()
    else:
        sys.exit(main(sys.argv[1:]))
