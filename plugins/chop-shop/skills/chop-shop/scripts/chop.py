"""Launcher for the chop-shop scripts: finds Blender and runs the right script.

python -I chop.py <command> [arguments]

  where                         print the Blender that will be used
  probe   <source> [bins]       measure a mesh: bounding box, islands, histograms (Blender)
  cut     <parts.json> <source> <target.glb>   cut into named, pivoted parts (Blender)
  preview <model.glb> <folder> [spread] [clip] [frames]   color views, exploded views, clip frames (Blender)
  sheet   <preview-folder> <target-folder> [title]        preview sheets with legend (Pillow)
  clips   <parts.json> <in.glb> <out.glb> [moods.json] [--only idle,hit]   node clips by role (plain Python)
  tree    <a.glb> [<b.glb>]     print or compare the node tree (plain Python)
  export  <model.glb> [--fbx <out.fbx>] [--stl <folder>] [--height-mm N]   FBX and STL per part (Blender)

Blender is taken from the environment variable CHOP_BLENDER, else `blender` on the PATH, else the usual install
folders on Windows, macOS and Linux. Every Blender run uses -b --factory-startup, so no user add-on can interfere.
"""
import glob
import os
import shutil
import string
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BLENDER_COMMANDS = {'probe': 'probe.py', 'cut': 'cut.py', 'preview': 'preview.py', 'export': 'export.py'}
PLAIN_COMMANDS = {'sheet': 'sheet.py', 'clips': 'clips.py', 'tree': 'tree.py'}


def find_blender():
    env = os.environ.get('CHOP_BLENDER')
    if env:
        return env if os.path.isfile(env) else None
    found = shutil.which('blender')
    if found:
        return found
    patterns = [
        os.path.join(os.environ.get('ProgramFiles', ''), 'Blender Foundation', 'Blender *', 'blender.exe'),
        os.path.join(os.environ.get('ProgramFiles(x86)', ''), 'Steam', 'steamapps', 'common', 'Blender', 'blender.exe'),
        '/Applications/Blender.app/Contents/MacOS/Blender',
        '/usr/bin/blender', '/usr/local/bin/blender', '/snap/bin/blender',
        os.path.expanduser('~/blender*/blender'),
    ]
    if os.name == 'nt':
        for letter in string.ascii_uppercase:
            patterns.append(letter + ':\\Program Files\\Blender Foundation\\Blender *\\blender.exe')
            patterns.append(letter + ':\\Program Files (x86)\\Steam\\steamapps\\common\\Blender\\blender.exe')
    for pattern in patterns:
        hits = sorted(glob.glob(pattern), key=lambda p: [int(t) if t.isdigit() else 0 for t in p.replace('.', ' ').split()])
        if hits:
            return hits[-1]
    return None


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ('-h', '--help'):
        print(__doc__)
        return 0
    cmd, rest = sys.argv[1], sys.argv[2:]
    if cmd == 'where':
        path = find_blender()
        print(path or 'Blender not found: install Blender or set CHOP_BLENDER to the full path of the program')
        return 0 if path else 1
    if cmd in PLAIN_COMMANDS:
        return subprocess.call([sys.executable, '-I', os.path.join(HERE, PLAIN_COMMANDS[cmd])] + rest)
    if cmd in BLENDER_COMMANDS:
        blender = find_blender()
        if not blender:
            print('Blender not found: install Blender or set CHOP_BLENDER to the full path of the program')
            return 1
        return subprocess.call([blender, '-b', '--factory-startup', '--python-exit-code', '1', '-P', os.path.join(HERE, BLENDER_COMMANDS[cmd]), '--'] + rest)
    print('Unknown command:', cmd)
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main())
