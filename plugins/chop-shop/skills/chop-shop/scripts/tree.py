"""Print the node tree of a GLB, or compare the node trees of two GLBs.

python -I tree.py <a.glb>             print name, parent, translation, triangles of every node
python -I tree.py <a.glb> <b.glb>     compare names, parents and translations (tolerance 0.002), exit 1 on a difference

Triangles are counted from the index accessors of each node's mesh. No Blender needed.
"""
import json
import struct
import sys


def read(path):
    with open(path, 'rb') as handle:
        data = handle.read()
    size = struct.unpack('<I', data[12:16])[0]
    gltf = json.loads(data[20:20 + size])
    nodes = gltf['nodes']
    parent = {}
    for i, node in enumerate(nodes):
        for child in node.get('children', []):
            parent[child] = i
    out = {}
    clips = [a['name'] for a in gltf.get('animations', [])]
    for i, node in enumerate(nodes):
        tris = 0
        if 'mesh' in node:
            for prim in gltf['meshes'][node['mesh']]['primitives']:
                tris += gltf['accessors'][prim['indices']]['count'] // 3
        out[node['name']] = (nodes[parent[i]]['name'] if i in parent else None, node.get('translation', [0, 0, 0]), tris, clips)
    return out


def main():
    a = read(sys.argv[1])
    if len(sys.argv) == 2:
        for name, (parent, t, tris, _) in a.items():
            print(name, parent or '-', [round(v, 3) for v in t], tris)
        print('NODES', len(a), 'TRIANGLES', sum(v[2] for v in a.values()), 'CLIPS', len(next(iter(a.values()))[3]))
        return
    b = read(sys.argv[2])
    problems = []
    for name in sorted(set(a) | set(b)):
        if name not in a or name not in b:
            problems.append(f'only in {"first" if name in a else "second"}: {name}')
            continue
        if a[name][0] != b[name][0]:
            problems.append(f'{name}: parent {a[name][0]} vs {b[name][0]}')
        if max(abs(x - y) for x, y in zip(a[name][1], b[name][1])) > 0.002:
            problems.append(f'{name}: translation {a[name][1]} vs {b[name][1]}')
    ta, tb = sum(v[2] for v in a.values()), sum(v[2] for v in b.values())
    print('NODES', len(a), len(b), 'TRIANGLES', ta, tb, 'DIFF %.2f%%' % (100 * (tb - ta) / ta))
    for line in problems:
        print('DIFF', line)
    print('TREES EQUAL' if not problems else 'TREES DIFFER')
    sys.exit(1 if problems else 0)


main()
