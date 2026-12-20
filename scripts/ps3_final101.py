from pathlib import Path as P
import json,zipfile,struct,hashlib,sys,re
from collections import defaultdict
from ps3_build_03_eboot_and_btx_engine import patch_btx_zero_delta,encode_text_to_bytes,scan_btx_strict
from ps3_build_05_build_all_assets import pack_sparse_delta,diff_to_sparse_spans
if not __debug__:raise RuntimeError('Assertions required')
b=P('work/ps3_build')
out=P('work/ps3_final101');out.mkdir(exist_ok=True)
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(data):return hashlib.sha256(data).hexdigest()
inv=read(P('work/ps3_audit/ps3_archives_inventory.json'))
root=P(inv['ps3_root'])/'PS3_GAME/USRDIR'
z=zipfile.ZipFile(b/'ps3_delta.zip')
assert sha((b/'ps3_delta.zip').read_bytes())=='b5bb9a8c15d3ff6bc1e4d32ae0f58c751d64b5dfb340bb72b98a345ce0a41bb2'
m=json.loads(z.read('manifest.json'))
codes={v['char']:int(k,16) for k,v in read(b/'fonts/ps3_charmap.json')['code_to_entry'].items()}
texts=defaultdict(lambda:defaultdict(dict))
edits={}
for g in ('exact','priority','fuzzy'):
 for r in read(P('output/PS3_translation')/(g+'.json')):
  t=r['zh']
  if not t:continue
  f,key=r['stable_id'].split('#text:');bi,i=map(int,key.split('/JPN/'))
  if f=='cfdata/zzz01.e' and bi==1 and i in (4222,4229):t=t.replace('【A键】','【○键】')
  if t!=r['zh']:edits[r['stable_id']]=t
  def tags(s):return re.findall(r'<<>|<>>|<[^<>]*>|\\n|%[-+0-9.]*[diusfxX]',s)
  assert tags(t)==tags(r['jp']),r['stable_id']
  assert i not in texts[f][bi]
  texts[f][bi][i]=t
usa={
'cfdata/e4102.e':(4,{2:('Uh.... Where am I?','Where am I...?')}),
'cfdata/e6054.e':(22,{6:('We finally got out of there.','We finally made it out.'),7:("I don't get it. What the heck is that EZI guy, anyway?","I don't get it. What the heck is EZI?")}),
'cfdata/e8042.e':(2,{1:("Oh, Frederic! You've come back to us!","Frederic! You've come back to us...")})}
def adjusted(f,i,t):
 if i not in usa[f][1]:return t
 a,c=usa[f][1][i]
 assert a.encode() in t
 return t.replace(a.encode(),c.encode())
def expand(f,dst,block):
 jp,en=[block['subblocks'][lang] for lang in ('JPN ','USA ')]
 n=usa[f][0];q=en['q'];p=q+n
 assert jp['sub_end']==q
 buf=bytearray(dst[q:en['str_pool_start']])
 for idx,(i,t) in enumerate(en['entries'].items()):
  struct.pack_into('>I',buf,en['etab']+idx*8+4,len(buf))
  buf.extend(adjusted(f,i,t)+b'\0')
 assert p+len(buf)==en['sub_end']
 struct.pack_into('>I',buf,8,len(buf))
 dst[q:en['sub_end']]=bytes(n)+buf
 struct.pack_into('>I',dst,jp['q']+8,p-jp['q'])
def check(f,src,dst):
 blocks=scan_btx_strict(dst)[0];orig=scan_btx_strict(src)[0]
 assert len(blocks)==len(orig)
 for bi,(a,c) in enumerate(zip(orig,blocks)):
  assert a['offset']==c['offset'] and a['size']==c['size'] and a['lang_order']==c['lang_order']
  for lang,s in a['subblocks'].items():
   u=c['subblocks'][lang]
   if f in usa and bi==0 and lang=='USA ':
    assert u['entries']=={i:adjusted(f,i,t) for i,t in s['entries'].items()}
    continue
   if not (f in usa and bi==0 and lang=='JPN '):assert (s['q'],s['sub_end'])==(u['q'],u['sub_end'])
   if lang!='JPN ':assert src[s['q']:s['sub_end']]==dst[s['q']:s['sub_end']]
   else:
    expected=dict(s['entries'])
    expected.update({i:encode_text_to_bytes(t,codes) for i,t in texts[f].get(bi,{}).items()})
    assert expected==u['entries'],(f,bi)
elf=(b/'patched_eboot/EBOOT_skipT_rt.elf').read_bytes()
assert sha(elf)==m['eboot']['patched_elf_sha256']
check('eboot.elf',P('work/ps3_audit/EBOOT.elf').read_bytes(),elf)
boot=(b/'patched_eboot/EBOOT_skipT.BIN').read_bytes()
assert sha(boot)=='82fd10fe687f4f73a76d42ffb7f4d978e6c8f4b7d00f3e7e0a5589941ef8e8aa'
assert sha((root/'EBOOT.BIN').read_bytes())==m['eboot']['retail_bin_sha256']
manifest=[['EBOOT.BIN',m['eboot']['retail_bin_sha256'],sha(boot)]]
def spans(data):
 p=4;end=0
 for _ in range(struct.unpack_from('>I',data)[0]):
  off,n=struct.unpack_from('>QI',data,p);p+=12
  assert off>=end and p+n<=len(data)
  yield off,data[p:p+n];p+=n;end=off+n
 assert p==len(data)
fixes={s.split('#')[0] for s in edits}|set(usa)
entries={r['file']:r for r in m['modified_entries']}
assert set(texts)-{'eboot.elf'}<=entries.keys()
if __name__=='__main__':
 with zipfile.ZipFile(out/'data.zip','w',zipfile.ZIP_DEFLATED) as result:
  result.writestr('EBOOT.BIN',boot)
  for arc,meta in m['archives'].items():
   path=root/'archives'/arc
   changes=list(spans(z.read(arc+'.delta')))
   assert path.stat().st_size==meta['size']
   with path.open('rb') as fp:
    assert sha(fp.read(65536))==meta['header_64k_sha256']
    for f in sorted(fixes):
     r=entries[f]
     if r['archive']!=arc:continue
     start=r['offset'];fp.seek(start);src=fp.read(r['orig_size'])
     blocks=scan_btx_strict(src)[0];dst=bytearray(src)
     for bi,rows in texts[f].items():
      if f in usa and bi==0:expand(f,dst,blocks[bi])
      rep=patch_btx_zero_delta(dst,blocks[bi]['offset'],rows,codes)
      assert rep['mode']=='MODE_A_INPLACE',(f,rep)
      print(f,bi,rep['free_tail_len'],flush=True)
      lo=start+blocks[bi]['offset'];hi=lo+blocks[bi]['size']
      keep=[]
      for off,v in changes:
       if off+len(v)<=lo or off>=hi:keep.append((off,v))
       else:
        if off<lo:keep.append((off,v[:lo-off]))
        if off+len(v)>hi:keep.append((hi,v[hi-off:]))
      changes=keep+diff_to_sparse_spans(src[lo-start:hi-start],bytes(dst[lo-start:hi-start]),lo)
     check(f,src,bytes(dst))
    data=pack_sparse_delta(changes)
    result.writestr(arc,data)
    fp.seek(0);h=hashlib.sha256();hh=hashlib.sha256()
    def copy(n,original=True):
     while n:
      part=fp.read(min(n,4194304));assert part
      h.update(part)
      if original:hh.update(part)
      n-=len(part)
    for off,v in spans(data):
     copy(off-fp.tell());copy(len(v),False);hh.update(v)
    copy(meta['size']-fp.tell())
    manifest.append(['archives/'+arc,h.hexdigest(),hh.hexdigest()])
    print(arc,flush=True)
  result.writestr('manifest', '\n'.join('\t'.join(r) for r in manifest))
 (out/'audit.json').write_text(json.dumps(dict(manifest=manifest,edits=edits),ensure_ascii=False,indent=2),encoding='utf8')
