"""Check the installed game tree, the TOC changes and every installed BTX record."""
import hashlib
import json
import struct
import sys
import zipfile
from pathlib import Path
from release_checks import AUDIT, ROOT, RELEASE, FONT, UNPACKED, XEX, digest, load, require
from btx_strict import parse_btx_strict
from build_charmap_and_audit_text import encode_text_to_bytes

src, dest, check = map(Path, sys.argv[1:4])
version = sys.argv[4] if len(sys.argv)>4 else '1.0'
require(version in ('1.0', '1.0.1', '1.0.2', '1.0.3'), 'Invalid release')
budget = load(AUDIT / 'compression_and_memory_audit.json')
assets = set(budget['assets_to_pack'])
toc = (dest / 'index.vmtoc').read_bytes()
expected = bytearray((src / 'index.vmtoc').read_bytes())
with zipfile.ZipFile(ROOT / ('work/ui103/delta.zip' if version=='1.0.3' else 'work/delta.zip')) as z:
    rows = [row.split('\t') for row in z.read('manifest.tsv').decode().splitlines()]
require({r[0] for r in rows} == assets | {'default.xex'}, 'Asset scope')
for name, idx, length, _, sha in rows:
    i = int(idx)
    if i < 0:
        require(digest((dest / name).read_bytes()) == sha, name)
    else:
        struct.pack_into('>IB', expected, i+32, int(length), expected[i+36] if version in ("1.0.2","1.0.3") else (2 if version == "1.0.1" and expected[i+36] == 2 else 1))
require(toc == expected, 'Unexpected TOC changes')
def tree(base):
    return {f.relative_to(base).as_posix().lower() for f in base.rglob('*') if f.is_file()}
files = tree(src)
require(files == tree(dest), 'File inventory changed')
unchanged = files - assets - {'default.xex', 'index.vmtoc'}
def file_hash(path):
    h = hashlib.sha256()
    with path.open('rb') as fp:
        for chunk in iter(lambda: fp.read(1024*1024), b''):
            h.update(chunk)
    return h.hexdigest()

for f in unchanged:
    require(file_hash(src/f) == file_hash(dest/f), f)
translations = {r['stable_id']: r['new_proofread'] for r in load(RELEASE)['entries']}
mapping = {v['char']: int(k,16) for k,v in load(FONT/'new_charmap.json')['code_to_entry'].items()}
if version == '1.0.3':
    data = (dest/'default.xex').read_bytes()
    overlay = load(AUDIT/'ui103.json')
    for group, pos, source, zh in overlay['edits']:
        if group == 'external':
            off = int(pos,16)
            value = encode_text_to_bytes(zh,mapping)+bytes(1)
            require(data[off:off+len(value)]==value,pos)
            continue
        file, blob = ('default.xex',group) if isinstance(group,int) else group.split('#')
        translations[f'{file}#text:{blob}/JPN/{pos}'] = zh
def decoded(name):
    if version == '1.0.3' and name not in overlay['decoded']:
        return Path('D:/TrustyBell-verify-v102')/name
    return check/name

count = 0
for b in load(AUDIT / 'new_text_btx_capacity_manifest.json')['per_blob']:
    name = b['file']
    offset = int(b['btx_offset_hex'],16)
    def block(path):
        with path.open('rb') as fp:
            fp.seek(offset)
            return parse_btx_strict(fp.read(b['btx_total_bytes']),0)['subblocks']
    old = block(XEX if name == 'default.xex' else UNPACKED/name)
    new = block(dest/name if name == 'default.xex' else decoded(name))
    jp = old.pop('JPN ')['entries']
    current = new.pop('JPN ')['entries']
    require(old == new and jp.keys() == current.keys(), name)
    for sid, raw in jp.items():
        key = f"{name}#text:{b['blob']}/JPN/{sid}"
        target = encode_text_to_bytes(translations[key],mapping) if key in translations else raw
        require(current[sid] == target, key)
        count += 1
for name, _, _, _, sha in rows:
    if name != 'default.xex':
        if version == '1.0.3' and name not in overlay['decoded']:
            require(file_hash(dest/name)==file_hash(Path('D:/TrustyBell-JP-ZHCN-v1.0.2')/name),name)
        require(file_hash(decoded(name)) == sha, name)
report = dict(assets=len(assets),unchanged_files=len(unchanged),records=count,
              tree_bytes=sum((dest/f).stat().st_size for f in files),
              toc_sha256=digest(toc),xex_sha256=digest((dest/'default.xex').read_bytes()),
              installer_sha256=digest((ROOT/('output/TrustyBell-JP-ZHCN.exe' if version == '1.0' else f'output/TrustyBell-JP-ZHCN-v{version}.exe')).read_bytes()))
print(report)
(AUDIT/('installed_release_v'+version.replace('.', '')+'.json')).write_text(json.dumps(report,indent=2),encoding='utf8')
