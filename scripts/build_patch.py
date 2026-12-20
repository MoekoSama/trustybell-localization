"""Generate release deltas against the verified JP installation."""
import io
import struct
import sys
import zipfile
from collections import defaultdict
from pathlib import Path
from PIL import Image, ImageChops, ImageStat
from release_checks import (AUDIT, FONT, ROOT, UNPACKED, XEX, digest, load,
                            require, verify_release)

BASE = Path(sys.argv[1])
TOC = (BASE / 'index.vmtoc').read_bytes()
require(digest(TOC) == 'd10f411093d804cd2f3b55ba948e75be64b608bd8760d47a8ba56ce211c697b0', 'Wrong index')
require(digest(XEX.read_bytes()) == 'c404e9ee647777275f5b1deec4af261ca3fa4b55e5645c10b7732a02fa95d50a', 'Wrong executable')
edits = defaultdict(list)


def add(name, start, data):
    edits[name].append((start, data))


def bc3(image, original, preserve_menu):
    """Retain JP menu blocks on all levels below the localized subtitle."""
    payload = bytearray()
    width, height = image.size
    while True:
        buf = io.BytesIO()
        image.save(buf, format='DDS', pixel_format='DXT5')
        encoded = buf.getvalue()
        require(encoded[84:88] == b'DXT5', 'BC3 encoder unavailable')
        level = encoded[128:]
        require(len(level) == ((width+3)//4)*((height+3)//4)*16, 'BC3 level size')
        if preserve_menu and height >= 16:
            cut = ((height * 320 // 512 + 3)//4) * ((width+3)//4)*16
            level = level[:cut] + original[len(payload)+cut:len(payload)+len(level)]
        payload.extend(level)
        if width == height == 1:
            return payload
        width, height = max(1, width//2), max(1, height//2)
        image = image.resize((width, height), Image.Resampling.LANCZOS)


verify_release(True, add)
images = load(AUDIT / 'finished_66_images_writeback_manifest.json')
errors = []
for m in images['entries']:
    if not m['changed']:
        continue
    name = m['container']
    pos = int(m['jp_pix_abs_hex'], 16)
    with (UNPACKED / name).open('rb') as fp:
        fp.seek(pos - 128)
        header, original = fp.read(128), fp.read(m['jp_pix_size'])
    with Image.open(Path(images['source_dir_readonly']) / m['png_rel']) as im:
        data = bc3(im, original, name == 'title.bmd')
        require(len(data) == len(original), name)
        decoded = Image.open(io.BytesIO(header + data)).convert('RGBA')
        diff = ImageChops.difference(decoded.convert('RGBa'), im.convert('RGBa'))
        errors.append(max(ImageStat.Stat(diff).mean))
        require(errors[-1] < 12, m['png_rel'])
        add(name, pos, data)
print('BC3 mip chains:', len(errors), 'max mean channel error:', max(errors))
for name in ('p1.fnt', 'p1_g.fnt'):
    add(name, 0, (FONT / name).read_bytes())
assets = load(AUDIT / 'compression_and_memory_audit.json')['assets_to_pack']
require(set(edits) == set(assets) | {'default.xex'}, 'Scope mismatch')
offsets = {TOC[i:i+32].split(b'\0')[0].decode().lower().replace('\\','/'):i for i in range(0,len(TOC),48)}
require(len(offsets) == 1107, 'TOC duplicates')
with zipfile.ZipFile(ROOT / 'work/delta.zip', 'w', compression=zipfile.ZIP_DEFLATED) as archive:
    manifest = []
    for name in sorted(edits):
        raw = (XEX if name == 'default.xex' else UNPACKED / name).read_bytes()
        buf = bytearray(raw)
        delta = bytearray()
        end = 0
        for pos, part in sorted(edits[name]):
            require(end <= pos and pos + len(part) <= len(raw), name)
            end = pos + len(part)
            buf[pos:end] = part
            delta.extend(struct.pack('<ii', pos, len(part)))
            delta.extend(part)
        if name.endswith('.fnt'):
            del buf[end:]
        idx = offsets.get(name, -1)
        require(idx >= 0 or name == 'default.xex', name)
        archive.writestr(name, delta)
        manifest.append(f'{name}\t{idx}\t{len(buf)}\t{digest(raw)}\t{digest(buf)}')
    archive.writestr('manifest.tsv', '\n'.join(manifest))
print('Release delta entries:', len(manifest))
