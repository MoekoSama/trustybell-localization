"""Verify the effective v1.0.4 text and input prompts, including unchanged blocks."""
import json
import re
import struct
from collections import Counter
from pathlib import Path
from btx_strict import parse_btx_strict
from release_checks import ROOT, AUDIT, FONT, load, require, digest
from restore_controls import controls

stage=ROOT/'work/ui104'
overlay=load(AUDIT/'ordered104.json')
old=load(AUDIT/'ui103.json')
reverse={int(k,16):v['char'] for k,v in load(FONT/'new_charmap.json')['code_to_entry'].items()}
source={(r['file'],r['blob'],r['id']):r for r in load(ROOT/'work/jp_text_all.json')['records']}
stat=Counter()
wrap=[]
def decode(raw):
    out=[]
    i=0
    while i<len(raw):
        if raw[i]<128:
            out.append(chr(raw[i]))
            i+=1
        else:
            code=int.from_bytes(raw[i:i+2],'big')
            out.append(reverse[code])
            i+=2
    return ''.join(out)

for b in load(AUDIT/'new_text_btx_capacity_manifest.json')['per_blob']:
    name=b['file']
    if name=='default.xex':
        path=stage/'patch'/name
    elif name in overlay['decoded']:
        path=stage/'check'/name
    else:
        path=Path('D:/TrustyBell-verify-v103' if name in old['decoded'] else 'D:/TrustyBell-verify-v102')/name
    with path.open('rb') as fp:
        fp.seek(int(b['btx_offset_hex'],16))
        data=fp.read(b['btx_total_bytes'])
    h=parse_btx_strict(data,0)['subblocks']['JPN ']
    last=h['str_pool_start']
    for i,(num,raw) in enumerate(h['entries'].items()):
        k=name,b['blob'],num
        r=source.pop(k)
        pos=h['q']+struct.unpack_from('>I',data,h['q']+h['etab']+8*i+4)[0]
        require(last<=pos and data[pos:pos+len(raw)+1]==raw+bytes(1),str(k))
        last=pos+len(raw)+1
        require(last<=h['sub_end'],str(k))
        jp=r['jp_text']
        zh=jp if raw==bytes.fromhex(r['jp_hex']) else decode(raw)
        require(controls(jp)==controls(zh) and bool(jp)==bool(zh),str(k))
        if re.findall(r'<[^>]*>|\\n',jp)!=re.findall(r'<[^>]*>|\\n',zh):
            wrap.append(k)
        stat['records']+=1
        stat['format_fields']+=sum(t.startswith('%') for t in controls(zh))
        if '<<>' in jp and name.startswith('btldata/'):
            require(len(raw)==r['jp_bytes'] and '<<>' in zh and '<>>' in zh,str(k))
            stat['button_hints']+=1
    stat['blocks']+=1
require(not source and stat['button_hints']==6,'Missing entries')
current=(stage/'patch/default.xex').read_bytes()
previous=Path('D:/TrustyBell-JP-ZHCN-v1.0.3-Final/default.xex').read_bytes()
allowed=set()
for b in load(AUDIT/'new_text_btx_capacity_manifest.json')['per_blob']:
    if b['file']=='default.xex':
        h=parse_btx_strict(current,int(b['btx_offset_hex'],16))['subblocks']['JPN ']
        allowed.update(range(h['q']+h['etab'],h['sub_end']))
for entry in overlay['names']:
    p=int(entry['slot'],16)
    allowed.update(range(p,p+4))
    offset=struct.unpack_from('>I',current,p)[0]-0x82000000+0x2000
    require(decode(current[offset:].split(bytes(1),1)[0])==entry['full'],entry['full'])
require(len(previous)==len(current) and all(i in allowed for i,(a,b) in enumerate(zip(previous,current)) if a!=b),'Scope')
print(stat,'wrap-only',len(wrap))
(AUDIT/'freeze104.json').write_text(json.dumps(dict(stat,wrap_only=wrap,control_mismatches=0,overlaps=0,xex=digest(current)),indent=2),encoding='utf8')
