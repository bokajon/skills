"""Attach node clips to a cut model (output of cut.py), chosen by the role of each part.

python -I clips.py <name.parts.json> <in.glb> <out.glb> [moods.json] [--only idle,hit]

Reads the roles from the parts file and the moods from moods.json (next to this script unless given).
Writes one clip per mood that has at least one matching part, named `<name>_<mood>`, plus `<name>_show`: the moods in a
row, each blended in over 0.2 s from the end pose of the one before. Meshes and textures stay byte for byte (glbclips.Glb),
an existing target file stays untouched. Loops are checked: a sin curve in a loop needs hz * seconds to be whole.
"""
import json
import math
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from glbclips import Glb, blend_keys, quat_xyz, ramp

TAU = 2 * math.pi
BLEND = 0.2
args = [a for a in sys.argv[1:] if not a.startswith('--')]
only = None
if '--only' in sys.argv:
    only = sys.argv[sys.argv.index('--only') + 1].split(',')
    args = [a for a in args if a != ','.join(only)]
if len(args) < 3:
    sys.exit(__doc__)
parts_file, src, dst = args[:3]
templates = args[3] if len(args) > 3 else os.path.join(os.path.dirname(os.path.abspath(__file__)), 'moods.json')
spec = json.load(open(parts_file, encoding='utf-8'))
tmpl = json.load(open(templates, encoding='utf-8'))
name = spec['name']
glb = Glb(src, dst)

by_role = {}
for part in spec['parts']:
    if part['name'] in glb.nodes:
        by_role.setdefault(part.get('role', 'body'), []).append(part['name'])
missing = [p['name'] for p in spec['parts'] if p['name'] not in glb.nodes and not p.get('empty')]
if missing:
    print('NOT IN GLB', missing)


def model_height():
    """Height of the model in glTF units from the POSITION bounds of every mesh node at its rest position."""
    low, high = 1e9, -1e9
    for node in glb.gltf['nodes']:
        if 'mesh' not in node:
            continue
        wy = glb.world(node['name'])[1]
        for prim in glb.gltf['meshes'][node['mesh']]['primitives']:
            acc = glb.gltf['accessors'][prim['attributes']['POSITION']]
            low, high = min(low, acc['min'][1] + wy), max(high, acc['max'][1] + wy)
    return max(high - low, 1e-6)


UNIT = model_height()
AXIS = {'x': 0, 'y': 1, 'z': 2}


def curve_value(curve, t, i, ch):
    delay = i * ch.get('delay_step', 0.0)
    amp_scale = max(0.0, 1 - ch.get('falloff', 0.0) * i)
    kind = curve['type']
    if kind == 'sin':
        return amp_scale * curve['amp'] * math.sin(TAU * curve['hz'] * t + curve.get('phase', 0.0) + i * ch.get('phase_step', 0.0))
    if kind == 'kick':
        u = t - curve['at'] - delay
        return 0.0 if u < 0 else amp_scale * curve['amp'] * math.exp(-curve['decay'] * u) * math.sin(TAU * curve['hz'] * u)
    if kind == 'keys':
        keys = [[k[0] + delay] + list(k[1:]) for k in curve['keys']]
        return amp_scale * blend_keys(t, [tuple(k) for k in keys])
    sys.exit('unknown curve type ' + kind)


def check(mood_name, mood):
    for ch in mood['channels']:
        for curve in ch['curves']:
            if mood.get('loop') and curve['type'] != 'sin':
                sys.exit(f'{mood_name}: a loop may hold sin curves only')
            if mood.get('loop') and abs(curve['hz'] * mood['seconds'] - round(curve['hz'] * mood['seconds'])) > 1e-6:
                sys.exit(f'{mood_name}: hz * seconds must be whole in a loop ({curve})')


def targets(ch):
    return by_role.get(ch['role'], []) + [n for n in ch.get('parts', []) if n in glb.nodes]


def keys_of(mood):
    keys = set()
    for ch in mood['channels']:
        for node in targets(ch):
            keys.add((node, ch['path']))
    return keys


def pose(mood_name, t):
    """{(node, 'rot'|'pos'|'scale'): [x, y, z]} at time t (clamped to the mood's length); only parts that a channel moves."""
    mood = tmpl['moods'][mood_name]
    t = min(t, mood['seconds'])
    out = {}
    for ch in mood['channels']:
        for i, node in enumerate(targets(ch)):
            vec = out.setdefault((node, ch['path']), [0.0, 0.0, 0.0])
            value = sum(curve_value(c, t, i, ch) for c in ch['curves'])
            if ch['axis'] == 'all':
                vec[0] += value
                vec[1] += value
                vec[2] += value
            else:
                vec[AXIS[ch['axis']]] += value
    return out


def to_frame(p, keys):
    frame = {}
    for node, path in keys:
        v = p.get((node, path), [0.0, 0.0, 0.0])
        if path == 'rot':
            frame[(node, 'rotation')] = quat_xyz(*v)
        elif path == 'pos':
            r = glb.rest[node]
            frame[(node, 'translation')] = [r[k] + v[k] * UNIT for k in range(3)]
        else:
            frame[(node, 'scale')] = [1 + v[k] for k in range(3)]
    return frame


def add_mood(mood_name):
    mood = tmpl['moods'][mood_name]
    check(mood_name, mood)
    keys = keys_of(mood)
    if not keys or (mood.get('needs') and mood['needs'] not in by_role):
        print('skip', mood_name, '(no part with the role', mood.get('needs') or sorted({c['role'] for c in mood['channels']}), ')')
        return
    glb.add_clip(f'{name}_{mood_name}', mood['seconds'], lambda t: to_frame(pose(mood_name, t), keys))


def add_show():
    order = [m for m in tmpl['show'] if m in tmpl['moods'] and keys_of(tmpl['moods'][m]) and tmpl['moods'][m].get('needs', 'root') in by_role]
    segments, start = [], 0.0
    for m in order:
        length = 1.6 if m == 'idle' else tmpl['moods'][m]['seconds']
        segments.append((start, length, m))
        start += length
    keys = set()
    for m in order:
        keys |= keys_of(tmpl['moods'][m])

    def frame(t):
        for i, (s, length, m) in enumerate(segments):
            if t < s + length or i == len(segments) - 1:
                p = pose(m, min(t - s, length))
                if i and t - s < BLEND:
                    _, plen, pm = segments[i - 1]
                    q, w = pose(pm, plen), ramp(t - s, 0.0, BLEND)
                    zero = [0.0, 0.0, 0.0]
                    p = {k: [q.get(k, zero)[a] * (1 - w) + p.get(k, zero)[a] * w for a in range(3)] for k in set(p) | set(q)}
                return to_frame(p, keys)

    glb.add_clip(f'{name}_show', round(start, 3), frame)


SOFT_ROLES = ('rope', 'sack', 'canopy', 'hose', 'sling')
for role in SOFT_ROLES:
    if role in by_role:
        print('soft part, simulated at runtime (no clip channel):', role, by_role[role])
print('roles', {r: len(v) for r, v in by_role.items()}, 'unit (model height)', round(UNIT, 3))
moods = only or list(tmpl['moods'])
add_show()
for m in moods:
    add_mood(m)
glb.save()
