from ps3_stage4_texture_pipeline import *
from pathlib import Path
from hashlib import sha256
out=Path('output/PS3_images')
out.mkdir(exist_ok=True)
inv=json.load(open(PS3_INV_JSON,encoding='utf8'))
files={x['norm']:x for x in inv['entries']}
only=set(inv['ps3_only_e']+inv['ps3_only_other'])
special={'title.bmd':[20],'appkeep.bmd':[229],'campdata/camp_grp0.bmd':[2]}
rows=[]
for f in sorted(only|set(special)):
 if not f.endswith(('.tex','.bmd','.e','.bop')):continue
 data=read_ps3_entry(files,f)
 for i,t in enumerate(find_ps3_textures(data)):
  group='changed_ui' if i in special.get(f,[]) else 'exclusive_containers'
  if f not in only and group!='changed_ui':continue
  im=decode_ntx3_level0(data,t)
  name=group+'/'+f.replace('/','_')+f'_{i:04}.png'
  if im is not None:
   p=out/name;p.parent.mkdir(exist_ok=True)
   im.save(p,compress_level=2)
   with Image.open(p) as check:assert check.tobytes()==im.tobytes()
  rows.append(dict(file=f,index=i,png=name if im else None,width=t['width'],height=t['height'],format=t['format']))
(out/'manifest.json').write_text(json.dumps(rows,indent=1),encoding='utf8')
print(len(rows),sum(not r['png'] for r in rows))
