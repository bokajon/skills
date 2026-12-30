"""Launcher for sprite-shop: finds Blender and runs the right script.

python -I bake.py <command> [arguments]

  where                                   print the Blender that will be used
  clips  <model>                          list the clips of a GLB or FBX with seconds and frame counts (Blender)
  render <model> <passes-folder> [render options]      raw passes of every chosen clip (Blender)
  pixel  <passes-folder> <new-folder> [pixel options]  palette, light steps, outline, sheets, WebP (Pillow, numpy)
  bake   <model> <new-folder> [options]   render and pixel in one go: <new-folder>/passes and <new-folder>/pixel

Options are listed at the top of render_passes.py (--clips --fps --size --samples --azimuth --elevation --margin
--include-end --colour-source) and pixelate.py (--palette --steps --light-cuts --outline --hold-top --palette-file
--scale --columns ...). `bake` sends every option to the script that knows it.

Blender is taken from SPRITE_SHOP_BLENDER, else CHOP_BLENDER, else `blender` on the PATH, else the usual install
folders (every drive on Windows, /Applications on macOS, /usr/bin on Linux). Every Blender run uses
-b --factory-startup, so no user add-on can interfere. A new folder is made for every output, nothing is overwritten.
"""
import glob
import os
import shutil
import string
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
RENDER_VALUE = {'--clips', '--fps', '--size', '--samples', '--azimuth', '--elevation', '--margin', '--colour-source'}
RENDER_FLAG = {'--include-end'}
NO_BLENDER = 'Blender not found: install Blender 4.4 or newer or set SPRITE_SHOP_BLENDER to the full path of the program'


def find_blender():
    for variable in ('SPRITE_SHOP_BLENDER', 'CHOP_BLENDER'):
        env = os.environ.get(variable)
        if env:
            return env if os.path.isfile(env) else None
    found = shutil.which('blender')
    if found:
        return found
    patterns = [os.path.join(os.environ.get('ProgramFiles', ''), 'Blender Foundation', 'Blender *', 'blender.exe'),
                '/Applications/Blender.app/Contents/MacOS/Blender', '/usr/bin/blender', '/usr/local/bin/blender',
                '/snap/bin/blender', os.path.expanduser('~/blender*/blender')]
    if os.name == 'nt':
        for letter in string.ascii_uppercase:
            patterns.append(f'{letter}:\\Program Files\\Blender Foundation\\Blender *\\blender.exe')
            patterns.append(f'{letter}:\\Program Files (x86)\\Steam\\steamapps\\common\\Blender\\blender.exe')
    for pattern in patterns:
        hits = sorted(glob.glob(pattern), key=lambda p: [int(t) if t.isdigit() else 0 for t in p.replace('.', ' ').split()])
        if hits:
            return hits[-1]
    return None


def run_blender(args):
    blender = find_blender()
    if not blender:
        print(NO_BLENDER)
        return 1
    return subprocess.call([blender, '-b', '--factory-startup', '--python-exit-code', '1', '-P', os.path.join(HERE, 'render_passes.py'), '--'] + args)


def run_pixel(args):
    return subprocess.call([sys.executable, '-I', os.path.join(HERE, 'pixelate.py')] + args)


def absolute(path):
    return os.path.abspath(path)


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ('-h', '--help'):
        print(__doc__)
        return 0
    cmd, rest = sys.argv[1], sys.argv[2:]
    if cmd == 'where':
        path = find_blender()
        print(path or NO_BLENDER)
        return 0 if path else 1
    if cmd == 'clips' and rest:
        return run_blender([absolute(rest[0]), '--list'])
    if cmd == 'render' and len(rest) >= 2:
        return run_blender([absolute(rest[0]), absolute(rest[1])] + rest[2:])
    if cmd == 'pixel' and len(rest) >= 2:
        return run_pixel([absolute(rest[0]), absolute(rest[1])] + rest[2:])
    if cmd == 'bake' and len(rest) >= 2:
        model, out, extra = absolute(rest[0]), absolute(rest[1]), rest[2:]
        render_args, pixel_args, i = [], [], 0
        while i < len(extra):
            if extra[i] in RENDER_FLAG:
                render_args.append(extra[i])
            elif extra[i] in RENDER_VALUE and i + 1 < len(extra):
                render_args += extra[i:i + 2]
                i += 1
            else:
                pixel_args.append(extra[i])
            i += 1
        if os.path.exists(out) and os.listdir(out):
            print(f'Folder is not empty, choose a new name: {out}')
            return 1
        os.makedirs(out, exist_ok=True)
        code = run_blender([model, os.path.join(out, 'passes')] + render_args)
        if code:
            return code
        return run_pixel([os.path.join(out, 'passes'), os.path.join(out, 'pixel')] + pixel_args)
    print('Unknown command or missing arguments:', cmd)
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main())
