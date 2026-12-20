"""Publish matched Xbox HDD overlays after installed-release verification."""
import json
import struct
import zipfile
from pathlib import Path
from release_checks import ROOT, AUDIT, load, digest, require

out = ROOT/'output'
old = Path('D:/TrustyBell-JP-ZHCN-v1.0.2')
current = Path('D:/TrustyBell-JP-ZHCN-v1.0.3-Final')
ui = load(AUDIT/'ui103.json')
files = sorted(ui['decoded'])
release = load(AUDIT/'installed_release_v103.json')
toc = (current/'index.vmtoc').read_bytes()
require(toc==(old/'index.vmtoc').read_bytes() and len(toc)==1107*48,'index')
require(len(files)==8 and release['records']==16744,'scope')
require(release['xex_sha256']==digest((current/'default.xex').read_bytes()),'exe')
old_hashes = load(AUDIT/'upgrade102.json')
old_hashes['default.xex'] = load(AUDIT/'installed_release_v102.json')['xex_sha256']
report = {'files':{},'archives':{}}
for name in files:
    require(name=='default.xex' or name in old_hashes and name.endswith('.e'),name)
    before = (old/name).read_bytes()
    after = (current/name).read_bytes()
    require(digest(before)==old_hashes[name] and before!=after,name)
    report['files'][name] = dict(old=digest(before),new=digest(after),bytes=len(after))
for i in range(0,len(toc),48):
    name = toc[i:i+32].split(b'\0')[0].decode().lower().replace('\\','/')
    raw,flag = struct.unpack_from('>IB',toc,i+32)
    size = (current/name).stat().st_size
    require(size<=raw and (flag or size==raw),name)
    if name in files:
        require(flag==3 and (size+4095)//4096*4096<=raw,name)
        with (current/name).open('rb') as f, (old/name).open('rb') as prior:
            require(f.read(256)==prior.read(256),name)
        report['files'][name].update(decoded=raw,spare=raw-size)
require(sum('spare' in entry for entry in report['files'].values())==7,'events')
for suffix,root in [('HDD-v1.0.2-to-v1.0.3',current),('Rollback-v1.0.3-to-v1.0.2',old)]:
    path = out/('TrustyBell-'+suffix+'.zip')
    with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED) as z:
        for name in files:
            z.write(root/name,name)
    with zipfile.ZipFile(path) as z:
        require(z.namelist()==files and all(z.read(n)==(root/n).read_bytes() for n in files),suffix)
    report['archives'][path.name]=digest(path.read_bytes())
    print(path.name,path.stat().st_size)
(AUDIT/'hdd103.json').write_text(json.dumps(report,indent=2),encoding='utf8')
