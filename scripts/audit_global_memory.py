"""Compare disc sizes, decoded sizes and hypothetical read alignment across builds."""
import csv
import json
import struct
from pathlib import Path

out = Path(__file__).resolve().parents[1] / 'output/porting_audit'
base = Path('D:/TrustyBell-JP-ZHCN')
roots = dict(jp=Path('D:/Trusty Bell - Chopin no Yume (Japan)'), v100=base,
             v101=Path(str(base)+'-v1.0.1'), v102=Path(str(base)+'-v1.0.2'))
report = {}
rows = {}
for key, root in roots.items():
    toc = (root/'index.vmtoc').read_bytes()
    if len(toc) != 1107*48:
        raise ValueError(key)
    for i in range(0, len(toc), 48):
        name = toc[i:i+32].split(b'\0')[0].decode().lower().replace('\\','/')
        raw, flag = struct.unpack_from('>IB', toc, i+32)
        path = root/name
        size = path.stat().st_size
        if flag > 3 or not size or (not flag and size != raw):
            raise ValueError(name)
        row = rows.setdefault(name,dict(name=name))
        row.update({key+'_raw':raw, key+'_flag':flag, key+'_disk':size})
        if key == 'v102':
            if raw > row['jp_raw'] or flag != row['jp_flag'] or size > raw:
                raise ValueError(name)
            if flag & 2:
                with path.open('rb') as a, (roots['jp']/name).open('rb') as b:
                    if a.read(256) != b.read(256):
                        raise ValueError(name)
    if len(rows) != 1107:
        raise ValueError('Index mismatch')
    def disk(n):
        return rows[n][key+'_disk']
    def raw(n):
        return rows[n][key+'_raw']
    def delta(n):
        return disk(n)-rows[n]['jp_disk']
    compressed = [n for n in rows if rows[n][key+'_flag']]
    def risks(k, align):
        return {n for n in compressed if (rows[n][k+'_disk']+align-1)//align*align > rows[n][k+'_raw']}
    event = max((n for n in rows if n.endswith('.e')),key=lambda n:raw(n)+disk(n))
    fixed = sum(raw(n) for n in rows if n.endswith(('appkeep.bmd','.fnt')))
    report[key] = dict(entries=len(rows),compressed=len(compressed),
        flags_changed=sum(r[key+'_flag']!=r['jp_flag'] for r in rows.values()),
        raw_changed={n:raw(n)-rows[n]['jp_raw'] for n in rows if raw(n)!=rows[n]['jp_raw']},
        disk_growth=sum(map(delta,rows)), larger_count=sum(delta(n)>0 for n in rows),
        largest_growth={n:delta(n) for n in sorted(rows,key=delta,reverse=True)[:5]},
        expanded=sorted(risks(key,1)),
        over_95pct=sum(disk(n)*100>raw(n)*95 for n in compressed),
        new_alignment_risks={a:sorted(risks(key,a)-risks('jp',a)) for a in (2048,4096,65536)},
        closest={n:raw(n)-disk(n) for n in sorted(compressed,key=lambda n:raw(n)-disk(n))[:6]},
        hypothetical_appkeep_fonts_event_and_input=dict(event=event,fixed=fixed,total=fixed+raw(event)+disk(event)))
with (out/'global_memory.csv').open('w',newline='',encoding='utf8') as f:
    writer = csv.DictWriter(f,fieldnames=next(iter(rows.values())).keys())
    writer.writeheader()
    writer.writerows(rows.values())
(out/'global_memory.json').write_text(json.dumps(report,indent=2),encoding='utf8')
for k,d in report.items():
    print(k,{**d,'new_alignment_risks':{a:len(v) for a,v in d['new_alignment_risks'].items()}})
