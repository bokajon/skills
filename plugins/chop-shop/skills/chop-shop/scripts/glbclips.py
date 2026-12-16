"""Shared helpers for node clips (used by clips.py).

Reads a GLB, appends animations (nodes move directly, no skeleton) and writes a new GLB.
Meshes and textures stay byte for byte. An existing target file is never touched.
"""
import json
import math
import os
import struct
import sys

FPS = 30


class Glb:
    def __init__(self, src, dst):
        if os.path.exists(dst):
            sys.exit(f'Target exists, choose a new name: {dst}')
        self.dst = dst
        with open(src, 'rb') as handle:
            data = handle.read()
        json_len = struct.unpack('<I', data[12:16])[0]
        self.gltf = json.loads(data[20:20 + json_len])
        bin_start = 20 + json_len + 8
        self.binary = bytearray(data[bin_start:bin_start + struct.unpack('<I', data[20 + json_len:24 + json_len])[0]])
        self.nodes = {n['name']: i for i, n in enumerate(self.gltf['nodes'])}
        for node in self.gltf['nodes']:
            assert 'rotation' not in node and 'scale' not in node and 'matrix' not in node, node['name']
        self.rest = {n['name']: n.get('translation', [0.0, 0.0, 0.0]) for n in self.gltf['nodes']}
        self.parent = {self.gltf['nodes'][c]['name']: n['name'] for n in self.gltf['nodes'] for c in n.get('children', [])}
        self.names = [a['name'] for a in self.gltf.get('animations', [])]

    def world(self, name):
        point = [0.0, 0.0, 0.0]
        while name:
            point = [point[k] + self.rest[name][k] for k in range(3)]
            name = self.parent.get(name)
        return point

    def _accessor(self, rows, kind, bounds=False):
        while len(self.binary) % 4:
            self.binary.append(0)
        offset = len(self.binary)
        for row in rows:
            self.binary.extend(struct.pack(f'<{len(row)}f', *row))
        self.gltf['bufferViews'].append({'buffer': 0, 'byteOffset': offset, 'byteLength': len(self.binary) - offset})
        entry = {'bufferView': len(self.gltf['bufferViews']) - 1, 'componentType': 5126, 'count': len(rows), 'type': kind}
        if bounds:
            entry['min'], entry['max'] = [min(r[0] for r in rows)], [max(r[0] for r in rows)]
        self.gltf['accessors'].append(entry)
        return len(self.gltf['accessors']) - 1

    def add_clip(self, name, seconds, frame):
        """`frame(t)` returns {(node, 'translation'|'rotation'|'scale'): value}; every node that ever appears is written for every frame."""
        if name in self.names:
            sys.exit(f'Clip already exists: {name}')
        count = max(2, round(seconds * FPS) + 1)
        times = [seconds * i / (count - 1) for i in range(count)]
        tracks = {}
        for t in times:
            for key, value in frame(t).items():
                tracks.setdefault(key, []).append(value)
        for key, rows in tracks.items():
            assert len(rows) == count, (name, key)
        time_accessor = self._accessor([[t] for t in times], 'SCALAR', bounds=True)
        samplers, channels = [], []
        for (node, path), rows in tracks.items():
            samplers.append({'input': time_accessor, 'output': self._accessor(rows, 'VEC4' if path == 'rotation' else 'VEC3'),
                             'interpolation': 'LINEAR'})
            channels.append({'sampler': len(samplers) - 1, 'target': {'node': self.nodes[node], 'path': path}})
        self.gltf.setdefault('animations', []).append({'name': name, 'samplers': samplers, 'channels': channels})
        self.names.append(name)
        print(name, 'seconds', seconds, 'channels', len(channels))

    def save(self):
        while len(self.binary) % 4:
            self.binary.append(0)
        self.gltf['buffers'][0]['byteLength'] = len(self.binary)
        head = json.dumps(self.gltf, separators=(',', ':')).encode()
        head += b' ' * (-len(head) % 4)
        with open(self.dst, 'xb') as out:
            out.write(struct.pack('<4sII', b'glTF', 2, 12 + 8 + len(head) + 8 + len(self.binary)))
            out.write(struct.pack('<I4s', len(head), b'JSON') + head)
            out.write(struct.pack('<I4s', len(self.binary), b'BIN\0') + bytes(self.binary))
        print('OK', self.dst, 'Clips', len(self.names))


def quat_xyz(x=0.0, y=0.0, z=0.0):
    """Rotate in degrees around the fixed X, Y and Z axes, in that order."""
    def one(axis, degrees):
        half = math.radians(degrees) / 2
        s, c = math.sin(half), math.cos(half)
        return [axis[0] * s, axis[1] * s, axis[2] * s, c]

    def mul(a, b):
        ax, ay, az, aw = a
        bx, by, bz, bw = b
        return [aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
                aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz]

    return mul(one((0, 0, 1), z), mul(one((0, 1, 0), y), one((1, 0, 0), x)))


def smooth(u):
    u = max(0.0, min(1.0, u))
    return u * u * (3 - 2 * u)


def ramp(t, start, length):
    return smooth((t - start) / length)


def spring(t, freq, decay):
    """Damped oscillation, starts at 1 (t >= 0), else 0."""
    if t < 0:
        return 0.0
    return math.exp(-decay * t) * math.cos(2 * math.pi * freq * t)


def kick(t, start, freq, decay, amp=1.0):
    """Oscillation that starts at 0 at `start` after a kick (sine) and decays."""
    if t < start:
        return 0.0
    u = t - start
    return amp * math.exp(-decay * u) * math.sin(2 * math.pi * freq * u)


def blend_keys(t, keys):
    """Values through [(second, value[, kind]), ...]. Kind of the section that ends at the key: 's' smooth (default),
    'i' accelerating (hit), 'o' decelerating, 'l' linear."""
    if t <= keys[0][0]:
        return keys[0][1]
    for a, b in zip(keys, keys[1:]):
        if t <= b[0]:
            u = (t - a[0]) / (b[0] - a[0])
            mode = b[2] if len(b) > 2 else 's'
            u = {'s': smooth(u), 'i': u ** 2.4, 'o': 1 - (1 - u) ** 2.4, 'l': u}[mode]
            return a[1] + (b[1] - a[1]) * u
    return keys[-1][1]
