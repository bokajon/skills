"""Assembles the images from `teile_vorschau.py` into preview sheets with a legend.

python -I teile_blatt.py <preview-folder> <target-folder> [title]

Writes 01-ansichten-farbe.jpg (four sides colour-coded), 02-auseinander-farbe.jpg,
03-auseinander-textur.jpg and, if single frames of a clip exist, 05-testanimation-einzelbilder.jpg
and 06-testanimation.webp. Each legend names colour, part and carrier. An existing file is
left untouched: the script aborts before writing.
"""
import json
import os
import sys

from PIL import Image, ImageDraw, ImageFont

src, dst = sys.argv[1], sys.argv[2]
title = sys.argv[3] if len(sys.argv) > 3 else ''
os.makedirs(dst, exist_ok=True)
BG = (30, 30, 36)
INK = (230, 228, 220)
DIM = (150, 150, 160)


def font(size):
    for name in ('segoeui.ttf', 'arial.ttf', 'DejaVuSans.ttf'):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def target(name):
    path = os.path.join(dst, name)
    if os.path.exists(path):
        sys.exit(f'Target already exists, choose another folder: {path}')
    return path


def tile(name, size):
    im = Image.open(os.path.join(src, name + '.png')).convert('RGBA')
    box = im.getbbox() or (0, 0, im.width, im.height)
    im = im.crop(box)
    im.thumbnail((size, size))
    out = Image.new('RGBA', (size, size), BG + (255,))
    out.alpha_composite(im, ((size - im.width) // 2, (size - im.height) // 2))
    return out


def legend(parts, height):
    f, small = font(22), font(16)
    rows = max(1, (height - 80) // 30)
    cols = (len(parts) + rows - 1) // rows
    im = Image.new('RGBA', (cols * 300 + 20, height), BG + (255,))
    d = ImageDraw.Draw(im)
    for i, part in enumerate(parts):
        x, y = 20 + (i // rows) * 300, 60 + (i % rows) * 30
        d.rectangle([x, y + 3, x + 22, y + 25], fill=part['farbe'])
        d.text((x + 32, y), part['name'], fill=INK, font=f)
        if part['traeger']:
            d.text((x + 32 + d.textlength(part['name'], font=f) + 8, y + 5), 'on ' + part['traeger'], fill=DIM, font=small)
    d.text((20, 18), f"{len(parts)} {'part' if len(parts) == 1 else 'parts'}", fill=INK, font=font(26))
    return im


def sheet(tiles, labels, side, name):
    size = tiles[0].width
    width = size * len(tiles) + (side.width if side else 0)
    im = Image.new('RGBA', (width, size + 70), BG + (255,))
    d = ImageDraw.Draw(im)
    d.text((20, 14), title, fill=INK, font=font(30))
    for i, (t, label) in enumerate(zip(tiles, labels)):
        im.alpha_composite(t, (i * size, 70))
        d.text((i * size + 20, size + 30), label, fill=DIM, font=font(22))
    if side:
        im.alpha_composite(side, (size * len(tiles), 70 + (size - side.height) // 2))
    im.convert('RGB').save(target(name), quality=90)


parts = json.load(open(os.path.join(src, 'teile.json'), encoding='utf-8'))
views = ['vorn', 'rechts', 'hinten', 'links']
sheet([tile('farbe_' + v, 620) for v in views], ['front', 'right', 'back', 'left'], legend(parts, 620), '01-ansichten-farbe.jpg')
sheet([tile('auseinander_farbe', 1000)], ['exploded view'], legend(parts, 1000), '02-auseinander-farbe.jpg')
sheet([tile('auseinander_textur', 1000)], ['exploded view, textured'], None, '03-auseinander-textur.jpg')

clips = sorted(n[:-4] for n in os.listdir(src) if n.startswith('clip_') and n.endswith('.png'))
if clips:
    frames = [Image.open(os.path.join(src, n + '.png')).convert('RGBA') for n in clips]
    box = frames[0].getbbox()
    for fr in frames[1:]:
        b = fr.getbbox()
        if b:
            box = (min(box[0], b[0]), min(box[1], b[1]), max(box[2], b[2]), max(box[3], b[3]))
    cut = []
    for fr in frames:
        c = Image.new('RGBA', fr.size, BG + (255,))
        c.alpha_composite(fr)
        c = c.crop(box)
        c.thumbnail((480, 480))
        cut.append(c)
    step = max(1, len(cut) // 8)
    picks = cut[::step][:8]
    w, h = picks[0].size
    strip = Image.new('RGB', (w * 4, h * ((len(picks) + 3) // 4)), BG)
    for i, c in enumerate(picks):
        strip.paste(c.convert('RGB'), ((i % 4) * w, (i // 4) * h))
    strip.save(target('05-testanimation-einzelbilder.jpg'), quality=90)
    cut[0].save(target('06-testanimation.webp'), save_all=True, append_images=cut[1:], duration=1000 // 24, loop=0, quality=85)
print('SHEET', dst)
