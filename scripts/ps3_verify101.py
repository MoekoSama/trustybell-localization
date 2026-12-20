from ps3_final101 import *
dest=out/'overlay/PS3_GAME/USRDIR'
count=0
checked=set()
for e in inv['entries']:
 f=e['norm'];arc=e['archive']
 if arc not in m['archives']:continue
 def get(base,n):
  with (base/'archives'/arc).open('rb') as fp:
   fp.seek(e['offset']);data=fp.read(n);assert len(data)==n;return data
 src=get(root,e['size'])
 if f not in entries:
  assert src==get(dest,e['size']),f
  continue
 r=entries[f]
 dst=get(dest,r['new_size'])
 if f not in fixes:assert sha(dst)==r['new_sha256'],f
 else:
  blocks=scan_btx_strict(src)[0]
  expected=bytearray(src)
  for bi,rows in texts[f].items():
   if f in usa and bi==0:expand(f,expected,blocks[bi])
   patch_btx_zero_delta(expected,blocks[bi]['offset'],rows,codes)
  if expected!=dst:
   with zipfile.ZipFile(b/'ps3_delta.zip') as orig:
    for p,v in spans(orig.read(arc+'.delta')):
     if e['offset']<=p<e['offset']+len(src):
      pos=p-e['offset']
      if not any(x['offset']<=pos<x['offset']+x['size'] for x in blocks):
       expected[pos:pos+len(v)]=v
  assert dst==expected,f
 if f in texts:check(f,src,dst)
 checked.add(f)
 count+=1
assert checked==entries.keys()
assert sha((dest/'EBOOT.BIN').read_bytes())==sha(boot)
print('PASS',count,len(edits),sum(len(rows) for blocks in texts.values() for rows in blocks.values()))

