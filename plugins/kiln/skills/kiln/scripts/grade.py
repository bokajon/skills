"""Grade a kiln GLB texture to the sheet's luminance distribution and saturation (quantile mapping).
python -I grade.py in.glb sheet.png out.glb [satTarget [blend]]  - never overwrites out."""
import json, struct, io, sys, os
from PIL import Image
import numpy as np
src, sheet, out = sys.argv[1:4]
if os.path.exists(out):
    sys.exit('exists: ' + out)
f = open(src, 'rb').read()
l = struct.unpack('<I', f[12:16])[0]
j = json.loads(f[20:20 + l])
binoff = 20 + l + 8
binlen = struct.unpack('<I', f[20 + l:24 + l])[0]
bin_ = bytearray(f[binoff:binoff + binlen])
bv = j['bufferViews'][j['images'][0]['bufferView']]
o = bv.get('byteOffset', 0)
tex = np.asarray(Image.open(io.BytesIO(bytes(bin_[o:o + bv['byteLength']]))).convert('RGB')).astype(np.float64) / 255
sh = np.asarray(Image.open(sheet).convert('RGB')).astype(np.float64) / 255
W = np.array([.2126, .7152, .0722])
lt, ls = tex @ W, sh @ W
mt, ms = lt > 0.06, ls > 0.06
qs = np.linspace(0, 100, 201)
src_q, dst_q = np.percentile(lt[mt], qs), np.percentile(ls[ms], qs)
blend = float(sys.argv[5]) if len(sys.argv) > 5 else 1.0
new_l = np.where(mt, np.interp(lt, src_q, dst_q), lt)
new_l = np.power(np.maximum(lt, 1e-4), 1 - blend) * np.power(np.maximum(new_l, 1e-4), blend)
ratio = np.where(lt > 1e-4, new_l / np.maximum(lt, 1e-4), 1.0)
res = np.clip(tex * ratio[..., None], 0, 1)
# desaturate toward the sheet's mean saturation
def sat(a, m):
    mx, mn = a.max(2), a.min(2)
    return ((mx - mn) / np.maximum(mx, 1e-3))[m].mean()
target = float(sys.argv[4]) if len(sys.argv) > 4 else sat(sh, ms)
k = min(1.0, target / sat(res, mt))
gray = (res @ W)[..., None]
res = np.clip(gray + (res - gray) * k, 0, 1)
print('sat before', round(sat(tex, mt), 3), 'target', round(target, 3), 'k', round(k, 3), 'after', round(sat(res, mt), 3))
buf = io.BytesIO()
Image.fromarray((res * 255 + .5).astype(np.uint8)).save(buf, 'JPEG', quality=92)
data = buf.getvalue()
while len(bin_) % 4:
    bin_.append(0)
j['bufferViews'].append({'buffer': 0, 'byteOffset': len(bin_), 'byteLength': len(data)})
j['images'][0]['bufferView'] = len(j['bufferViews']) - 1
bin_ += data
while len(bin_) % 4:
    bin_.append(0)
j['buffers'][0]['byteLength'] = len(bin_)
js = json.dumps(j, separators=(',', ':')).encode()
while len(js) % 4:
    js += b' '
total = 12 + 8 + len(js) + 8 + len(bin_)
with open(out, 'wb') as g:
    g.write(b'glTF' + struct.pack('<II', 2, total) + struct.pack('<I', len(js)) + b'JSON' + js + struct.pack('<I', len(bin_)) + b'BIN\x00' + bytes(bin_))
print('written', out, total)
