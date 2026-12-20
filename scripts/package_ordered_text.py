"""Check decoded release files and publish HDD archives with no extra directory."""
import json
import hashlib
import struct
import zipfile
from pathlib import Path
from release_checks import ROOT, AUDIT, UNPACKED, XEX, load, digest, require
from btx_strict import parse_btx_strict

stage=ROOT/'work/ui104'
base=Path('D:/TrustyBell-JP-ZHCN-v1.0.3-Final')
stock=Path('D:/Trusty Bell - Chopin no Yume (Japan)')
patch=stage/'patch'
report=load(AUDIT/'ordered104.json')
files=sorted(report['decoded'])
prior=load(AUDIT/'upgrade102.json')
prior.update({k:v['new'] for k,v in load(AUDIT/'hdd103.json')['files'].items()})
toc=(base/'index.vmtoc').read_bytes()
require(toc==(patch/'index.vmtoc').read_bytes() and len(files)==37,'Inventory')
info={'files':{},'archives':{}}
original_toc=(stock/'index.vmtoc').read_bytes()
require(len(toc)==len(original_toc)==1107*48,'Index length')
for i in range(0,len(toc),48):
    name=toc[i:i+32].split(bytes(1))[0].decode().replace(chr(92),'/').lower()
    raw,flag=struct.unpack_from('>IB',toc,i+32)
    size=((patch if name in files else base)/name).stat().st_size
    jp_size=(stock/name).stat().st_size
    jp_raw,jp_flag=struct.unpack_from('>IB',original_toc,i+32)
    require(toc[i:i+32]==original_toc[i:i+32] and flag==jp_flag and raw<=jp_raw and 0<size<=raw,name)
    require(flag or size==raw,name)
    if flag:
        for align in (2048,4096,65536):
            require((size+align-1)//align*align<=raw or (jp_size+align-1)//align*align>jp_raw,name)
info['assets_scanned']=len(toc)//48
for f in files:
    require(f in prior and digest((base/f).read_bytes())==prior[f],f)
    path=(patch if f=='default.xex' else stage/'check')/f
    require(digest(path.read_bytes())==report['decoded'][f],f)
    new=(patch/f).read_bytes()
    require(digest(new)!=prior[f],f)
    info['files'][f]=dict(old=prior[f],new=digest(new),bytes=len(new))
    if f.endswith('.e'):
        require(new[:256]==(base/f).read_bytes()[:256],f)
        size=(UNPACKED/f).stat().st_size
        require(size==path.stat().st_size and (len(new)+4095)//4096*4096<=size,f)
        info['files'][f]['margin']=size-len(new)
for b in load(AUDIT/'new_text_btx_capacity_manifest.json')['per_blob']:
    f=b['file']
    if f not in files:
        continue
    def read(path):
        with path.open('rb') as fp:
            fp.seek(int(b['btx_offset_hex'],16))
            data=fp.read(b['btx_total_bytes'])
            return data,parse_btx_strict(data,0)['subblocks']
    old,langs=read(XEX if f=='default.xex' else UNPACKED/f)
    new,current=read((patch if f=='default.xex' else stage/'check')/f)
    jp=langs.pop('JPN ')
    zh=current.pop('JPN ')
    require(langs==current and jp['entries'].keys()==zh['entries'].keys(),f)
    require(all(bool(v)==bool(zh['entries'][i]) for i,v in jp['entries'].items()),f)
    if f in report['tutorials']:
        start=jp['str_pool_start']
        end=start+jp['avail_pool_bytes']
        require(old[:start]==new[:start] and old[end:]==new[end:],f)
        for i,v in jp['entries'].items():
            if b'<<>' in v:
                require(len(zh['entries'][i])==len(v),f)
        if f.endswith('t0001.e'):
            require(b'A' in zh['entries'][32] and b'B' in zh['entries'][34],f)
require(len(report['names'])==8 and len(report['repaired'])==26,'Scope')
def publish(label,root,names):
    path=ROOT/'output'/('TrustyBell-'+label+'.zip')
    with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED,compresslevel=1) as out:
        for f in names:
            out.write(root/f,f)
    with zipfile.ZipFile(path) as check:
        require(check.namelist()==names and all(check.read(f)==(root/f).read_bytes() for f in names),label)
    with path.open('rb') as stream:
        info['archives'][path.name]=hashlib.file_digest(stream,'sha256').hexdigest()
    print(path.name,path.stat().st_size)
publish('HDD-v1.0.3-to-v1.0.4',patch,files)
publish('Rollback-v1.0.4-to-v1.0.3',base,files)
publish('Diagnostic-JP-Tutorial1',stock,['btldata/script/tutorial/t0001.e'])
(AUDIT/'hdd104.json').write_text(json.dumps(info,indent=2),encoding='utf8')
