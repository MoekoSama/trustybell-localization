"""Use one reserved MBC slot for the two-character life label on narrow status rows."""
import json
import struct
import subprocess
import zipfile
from pathlib import Path
from PIL import Image
from release_checks import ROOT, AUDIT, FONT, UNPACKED, load, digest, require
from btx_strict import parse_btx_strict
from decode_fonts_verified import parse_font, decode_glyph
from build_handdrawn_fonts import extract_raw_glyph, encode_glyph_2bpp, serialize_font_with_raw_bc

stage=ROOT/'work/life104a'
decoded=stage/'decoded'
packed=stage/'packed'
for d in [decoded,packed]:
    d.mkdir(parents=True,exist_ok=True)
base=Path('D:/TrustyBell-JP-ZHCN-v1.0.3-Final')
out=ROOT/'output'
codes={v['char']:int(k,16) for k,v in load(FONT/'new_charmap.json')['code_to_entry'].items()}
slot=0x9840
require(slot not in codes.values(),'Reserved code occupied')
toc=bytearray((base/'index.vmtoc').read_bytes())
require(digest(toc)==load(AUDIT/'installed_release_v103.json')['toc_sha256'],'Index')
names=['p1.fnt','p1_g.fnt']
sheet=Image.new('L',(144,96))
for row,name in enumerate(names):
    pf=parse_font(FONT/name)
    require(pf['data']==(Path('D:/TrustyBell-verify-v102')/name).read_bytes(),name)
    glyphs={code:extract_raw_glyph(pf,code,False) for code in pf['mbc_codes']}
    pair=Image.new('L',(48,48))
    for i,ch in enumerate('生命'):
        ink=decode_glyph(pf['data'],pf['mbc_glyphs'][codes[ch]])[0]
        sheet.paste(ink,(48*i,48*row))
        cropped=ink.crop(ink.getbbox())
        pair.paste(cropped.resize((21 if i==0 else 23,32 if i==0 else 35),Image.Resampling.LANCZOS),(1 if i==0 else 24,8 if i==0 else 6))
    glyphs[slot]=encode_glyph_2bpp(pair,32,98,168)
    bc=pf['data'][pf['bc_off']:pf['mbc_off']]
    raw=serialize_font_with_raw_bc(48,48,pf['pal'],bc,glyphs)
    require(len(raw)<=(UNPACKED/name).stat().st_size,name)
    (decoded/name).write_bytes(raw)
    new=parse_font(decoded/name)
    require(new['data'][new['bc_off']:new['mbc_off']]==bc and list(new['mbc_codes'])==sorted(glyphs),name)
    require(all(extract_raw_glyph(new,k,False)==v for k,v in glyphs.items()),name)
    sheet.paste(decode_glyph(raw,new['mbc_glyphs'][slot])[0],(96,48*row))
    pos=next(i for i in range(0,len(toc),48) if toc[i:i+32].split(b'\0')[0].decode().lower()==name)
    require(toc[pos+36]==3 and struct.unpack_from('>I',toc,pos+32)[0]==len(pf['data']),name)
    struct.pack_into('>I',toc,pos+32,len(raw))
    print(name,len(raw),len(raw)-len(pf['data']))
sheet.resize((576,384),Image.Resampling.NEAREST).save(AUDIT/'life_pair104a.png')
(packed/'index.vmtoc').write_bytes(toc)
with zipfile.ZipFile(out/'TrustyBell-Status-v1.0.4a-CN.zip') as z:
    buf=bytearray(z.read('default.xex'))
def menu(data):
    return parse_btx_strict(bytes(data),0x32050)['subblocks']['JPN ']
jp=menu(buf)
off=jp['q']+struct.unpack_from('>I',buf,jp['q']+jp['etab']+8*55+4)[0]
require(buf[off:off+2]==codes['血'].to_bytes(2,'big'),'HP slot')
buf[off:off+2]=slot.to_bytes(2,'big')
jp['entries'][55]=slot.to_bytes(2,'big')
require(menu(buf)['entries']==jp['entries'],'Menu')
(packed/'default.xex').write_bytes(buf)
subprocess.run([ROOT/'work/pack_events.exe',decoded,base,packed],check=True)
subprocess.run([ROOT/'work/unpack_bounded.exe',packed,stage/'check','.fnt'],check=True)
for name in names:
    require((stage/'check'/name).read_bytes()==(decoded/name).read_bytes(),name)
manifest={}
for suffix in ['LifePair','LifePair-Rollback']:
    path=out/('TrustyBell-Status-v1.0.4a-'+suffix+'.zip')
    sources={}
    for name in names+['index.vmtoc','default.xex']:
        root=packed if suffix=='LifePair' else (ROOT/'work/ui104/patch' if name=='default.xex' else base)
        sources[name]=(root/name).read_bytes()
    with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED) as z:
        for name,data in sources.items():
            z.writestr(name,data)
    with zipfile.ZipFile(path) as z:
        require(set(z.namelist())==set(sources) and all(z.read(n)==v for n,v in sources.items()),suffix)
    manifest[suffix]={n:digest(v) for n,v in sources.items()}
(AUDIT/'life_pair104a.json').write_text(json.dumps(manifest,indent=2),encoding='utf8')
