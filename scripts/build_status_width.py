"""Widen the read-only status label row and restore two independent MBC glyphs."""
import json
import struct
import zipfile
from release_checks import ROOT, AUDIT, FONT, XEX, load, require, digest
from btx_strict import parse_btx_strict
from decode_fonts_verified import parse_font
from build_handdrawn_fonts import extract_raw_glyph
from build_charmap_and_audit_text import encode_text_to_bytes

out = ROOT / 'output'
name = 'default.xex'
with zipfile.ZipFile(out/'TrustyBell-Status-v1.0.4a-Life.zip') as z:
    old = z.read(name)
require(digest(old)=='e48652f28a2bb3b66d0334a981a1ab6b9d963803b8976de57349f46e31edf079','Life input')
pair = (ROOT/'work/life104a/packed'/name).read_bytes()
require(digest(pair)==load(AUDIT/'life_pair104a.json')['LifePair'][name],'Pair input')
original = XEX.read_bytes()
offset = 0x2e57c
fmt = struct.Struct('>10i')
def row(buf, idx):
    return fmt.unpack_from(buf,offset+40*idx)

for buf in (original, old, pair):
    require([row(buf,i)[1] for i in range(-2,8)]==[51,69,55,56,57,58,71,72,73,74],'Status layout')
    require(row(buf,0)==(200,55,790,130,40,40,0,40,-1,1),'HP geometry')
    require(row(buf,2)==(200,57,790,195,120,48,0,40,-1,1),'Exp geometry')
    require(row(buf,3)[4:8]==(120,48,0,40),'Next geometry')
    require(buf.count(fmt.pack(*row(buf,0)))==1,'Ambiguous label')
data = bytearray(old)
struct.pack_into('>I',data,offset+16,80)
data = bytes(data)
require(row(data,0)==(200,55,790,130,80,40,0,40,-1,1),'Geometry')
require([i for i,(a,b) in enumerate(zip(old,data)) if a!=b]==[offset+19],'Unexpected diff')
codes = {v['char']:int(k,16) for k,v in load(FONT/'new_charmap.json')['code_to_entry'].items()}
jp = parse_btx_strict(data,0x32050)['subblocks']['JPN ']
for num,s in [(55,'生命'),(58,'还需'),(57,'经验值'),(51,'等级')]:
    require(jp['entries'][num]==encode_text_to_bytes(s,codes),s)
idx = list(jp['entries']).index(55)
pos = jp['q']+struct.unpack_from('>I',data,jp['q']+jp['etab']+8*idx+4)[0]
changes = [i for i,(a,b) in enumerate(zip(pair,data)) if a!=b]
require(len(pair)==len(data) and set(changes)<={offset+19,*range(pos,pos+4)},'Unexpected changes from LifePair')
for fn in ('p1.fnt','p1_g.fnt'):
    pf = parse_font(FONT/fn)
    installed = parse_font(ROOT/'work/life104a/check'/fn)
    for ch in '生命':
        require(extract_raw_glyph(pf,codes[ch],False)==extract_raw_glyph(installed,codes[ch],False),fn)
report = dict(before=row(old,0),after=row(data,0),changed=[hex(i) for i in changes],label=jp['entries'][55].hex())
for kind, payload in [('Life',data),('Restore-LifePair',pair)]:
    path = out/('TrustyBell-Status-v1.0.4b-'+kind+'.zip')
    with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr(name,payload)
    with zipfile.ZipFile(path) as z:
        require(z.namelist()==[name] and z.read(name)==payload,kind)
    report[kind]=dict(executable=digest(payload),archive=digest(path.read_bytes()))
print(report)
(AUDIT/'status104b.json').write_text(json.dumps(report,indent=2),encoding='utf8')
