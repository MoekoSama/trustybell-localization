"""Build a matched overlay and rollback against the first installed JP localization."""
import hashlib
import json
import struct
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
old = Path('D:/TrustyBell-JP-ZHCN')
stock = Path('D:/Trusty Bell - Chopin no Yume (Japan)')
stage = root / 'work/opening101'
index = 'index.vmtoc'
toc = bytearray((old / index).read_bytes())
jp = (stock / index).read_bytes()


def sha(data):
    return hashlib.sha256(data).hexdigest()


if sha(toc) != '105a52deb84877fb84e4709ef7355596ed8c764cf839cd3c2435ac9bb431bd81':
    raise ValueError('Unexpected v1.0 TOC')
if sha(jp) != 'd10f411093d804cd2f3b55ba948e75be64b608bd8760d47a8ba56ce211c697b0':
    raise ValueError('Unexpected JP TOC')

changes = {}
for i in range(0, len(toc), 48):
    name = jp[i:i+32].split(b'\0')[0].decode().lower().replace('\\', '/')
    size, flag = struct.unpack_from('>IB', toc, i+32)
    if jp[i+36] != 2 or flag != 1:
        continue
    if not name.startswith('cfdata/e0020') or not name.endswith('.e'):
        raise ValueError(name)
    before = (old / name).read_bytes()
    after = (stage / name).read_bytes()
    if not len(after) < size < len(before) or after[:256] != (stock / name).read_bytes()[:256]:
        raise ValueError(name)
    toc[i+36] = 2
    changes[name] = dict(old=len(before), new=len(after), decoded=size, toc_offset=i+36,
                         old_sha256=sha(before), new_sha256=sha(after))

if len(changes) != 8:
    raise ValueError('Unexpected opening asset count')
(stage / index).write_bytes(toc)
result = {'changes': changes, 'toc_sha256': sha(toc)}
for source, label in ((stage, 'OpeningFix-v1.0.1'), (old, 'Rollback-v1.0')):
    archive = root / 'output' / ('TrustyBell-' + label + '.zip')
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_STORED) as z:
        for name in [*changes, index]:
            z.write(source / name, name)
    with zipfile.ZipFile(archive) as z:
        if len(z.namelist()) != 9 or any(z.read(n) != (source / n).read_bytes() for n in z.namelist()):
            raise ValueError(archive)
    result[label] = sha(archive.read_bytes())
    print(archive, archive.stat().st_size)
(root / 'output/porting_audit/opening101.json').write_text(json.dumps(result, indent=2), encoding='utf8')
