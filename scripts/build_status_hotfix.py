"""Produce one-file status overlays against the verified v1.0.4 executable."""
import json
import struct
import zipfile
from release_checks import ROOT, AUDIT, FONT, XEX, digest, load, require
from btx_strict import parse_btx_strict
from build_charmap_and_audit_text import encode_text_to_bytes
from decode_fonts_verified import parse_font, decode_glyph

name = 'default.xex'
base = (ROOT/'work/ui104/patch'/name).read_bytes()
require(digest(base)==load(AUDIT/'hdd104.json')['files'][name]['new']=='33c5353590b35526d978351e58339d504313a33266d43b74ecdb8fa2dbb4d93e','Wrong v1.0.4')
mapping = {v['char']:int(k,16) for k,v in load(FONT/'new_charmap.json')['code_to_entry'].items()}
def encode(s):
    return encode_text_to_bytes(s,mapping)
for fn in ['p1.fnt','p1_g.fnt']:
    font = parse_font(FONT/fn)
    for ch in '血还需HP':
        pos = font['bc_glyphs'][ord(ch)] if ch.isascii() else font['mbc_glyphs'][mapping[ch]]
        require(decode_glyph(font['data'],pos)[0].getbbox(),fn+ch)
def blocks(data):
    return parse_btx_strict(data,0x32050)['subblocks']
retail=blocks(XEX.read_bytes())['JPN ']['entries']
require(retail[55]==b'HP' and retail[58]==b'Next','Unexpected retail labels')
summary={}
for variant,label in [('CN','血'),('HP','HP'),('Life','生命'),('Rollback',None)]:
    data=bytearray(base)
    expected=blocks(base)
    jp=expected['JPN ']
    allowed=set()
    if label:
        for num,old,new in [(55,'生命值',label),(58,'距升级还差','还需')]:
            idx=list(jp['entries']).index(num)
            start=jp['q']+struct.unpack_from('>I',data,jp['q']+jp['etab']+8*idx+4)[0]
            raw=encode(old)
            value=encode(new)
            require(data[start:start+len(raw)+1]==raw+b'\0' and len(value)==(4 if variant=='Life' else len(retail[num])),old)
            data[start:start+len(raw)]=value.ljust(len(raw),b'\0')
            jp['entries'][num]=value
            allowed.update(range(start,start+len(raw)))
    parsed=blocks(bytes(data))
    for lang,table in expected.items():
        require(parsed[lang]['entries']==table['entries'],lang)
    require(len(data)==len(base) and all(i in allowed for i,(u,v) in enumerate(zip(base,data)) if u!=v),variant)
    for entry in load(AUDIT/'ordered104.json')['names']:
        off=struct.unpack_from('>I',data,int(entry['slot'],16))[0]-0x82000000+0x2000
        require(data[off:].split(b'\0',1)[0]==encode(entry['full']),entry['full'])
    path=ROOT/'output'/('TrustyBell-Status-v1.0.4a-'+variant+'.zip')
    with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr(name,data)
    with zipfile.ZipFile(path) as z:
        require(z.namelist()==[name] and z.read(name)==data,path.name)
    summary[variant]=dict(executable=digest(data),archive=digest(path.read_bytes()),bytes=path.stat().st_size)
    print(variant,summary[variant])
(AUDIT/'status104a.json').write_text(json.dumps(summary,indent=2),encoding='utf8')
