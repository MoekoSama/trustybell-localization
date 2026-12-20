"""Rebuild ordered JPN text and a bounded read-only pool on the final v1.0.3 tree."""
import json
import re
import struct
import zipfile
from collections import defaultdict
from pathlib import Path
from release_checks import (AUDIT, ROOT, FONT, RELEASE, XEX, UNPACKED, load,
                            checked_text, digest, require, key)
from btx_strict import parse_btx_strict
from build_charmap_and_audit_text import encode_text_to_bytes

base = Path('D:/TrustyBell-JP-ZHCN-v1.0.3-Final')
stage = ROOT/'work/ui104'
rawdir = stage/'decoded'
output = stage/'patch'
output.mkdir(parents=True,exist_ok=True)
exe='default.xex'
ui=load(AUDIT/'ui103.json')
toc=(base/'index.vmtoc').read_bytes()
require(digest(toc)==load(AUDIT/'installed_release_v103.json')['toc_sha256'],'Index')
records=load(ROOT/'work/jp_text_all.json')['records']
tr=checked_text(records,load(RELEASE)['entries'])
external={}
for g,p,t,v in ui['edits']:
    if g=='external':
        external[t]=int(p,16)
    else:
        name,block=(exe,g) if isinstance(g,int) else g.split('#')
        tr[name,int(block),p]=v
codes={v['char']:int(k,16) for k,v in load(FONT/'new_charmap.json')['code_to_entry'].items()}
def enc(s):
    return encode_text_to_bytes(s,codes)

def put32(buf,pos,value):
    struct.pack_into('>I',buf,pos,value)

def read32(buf,pos):
    return struct.unpack_from('>I',buf,pos)[0]

def pointer_pos(h,i):
    return h['q']+h['etab']+8*i+4

def pointers(buf,h):
    return [h['q']+read32(buf,pointer_pos(h,i)) for i in range(h['count'])]

def tags(s):
    return re.findall(r'<<>|<>>|<[^>]*>|\\n|%[-+#0-9.*]*[a-zA-Z]',s)

# Body edits retain the speaker, timing, voice, wait and explicit line boundaries.
tutorials={
1:{
1:r'这附近的动物都不太强，\n随便打几下应该就能应付。\n不过，还是先温习一下怎么战斗吧？',
2:r'我记得，速度越快，\n就越早轮到自己行动，对吧？',
4:'先试着走几步吧。',
5:r'只要行动时间还没用完，\n我就能自由行动。',
6:r'只有行动时才会消耗时间。\n要是不知道接下来该怎么办，\n停下来慢慢想就好了。',
7:r'对了，除了移动，\n我还可以攻击呢。',
8:'这回试试按下攻击键吧。',
9:r'嗯，感觉不错！\n我渐渐想起该怎么战斗了。',
10:r'普通攻击一旦命中，\n就能补回一点行动时间。\n只要连续命中，就能多行动一会儿。\n还挺划算的呢！',
11:r'好，\n再试着攻击几次吧。',
13:'得等到下次轮到我了。',
14:r'对了，看到“下一位”这个标记，\n就说明接下来轮到我了。',
15:r'得提前做好准备，\n免得轮到我时手忙脚乱。',
18:r'看到这个标记就按下防御键，\n这样就能挡住攻击了。',
19:'机会只有一瞬间，可得看准了。',
20:r'还有，想逃跑的话，\n整个回合都得同时按住LB和RB。',
21:r'中途松手就逃不掉了。\n所以一看到“下一位”的标记，\n就得提前按住LB和RB。',
22:'这样就把基本操作都温习完了。',
23:r'好，再加把劲。\n我一定能行！'},
2:{6:'诶！？',9:r'用LB和RB切换道具，\n选好要用的道具后……',13:'接下来教你用必杀技。',
14:r'其实只要按下必杀技键就行。\n不消耗任何东西，想用几次都行。',
21:r'看你脚下是亮处还是暗处，\n使出的必杀技也会不同。',
31:'选择和使用道具',33:'亮处与暗处'},
3:{5:'以前只有行动时才会消耗时间吧？',6:r'从现在起，只要迈出第一步，\n行动时间就会开始倒计时。',
17:r'还有，从现在起，回响积攒得越多，\n必杀技的威力就越强。',
23:r'可惜，用一次必杀技，\n就会耗尽所有回响。\n也就是说，要用回响换取威力。',
41:'行动时间如何消耗',44:'敌人变形'}}
revisions={}
for r in records:
    f,b,i=key(r)
    if not f.startswith('btldata/script/tutorial/'):
        continue
    n=int(Path(f).stem[1:])
    if key(r) not in tr:
        continue
    text=tr[key(r)]
    if i in tutorials[n]:
        match=re.fullmatch(r'((?:<[^>]*>)+)([^<]+)((?:<[^>]*>)*)',text)
        require(match is not None,text)
        text=match[1]+tutorials[n][i]+match[3]
    if '<<>' in text:
        for a,z in [('A键','按下A键'),('B键','按下B键'),('Y键','按下Y键'),('左摇杆','推动左侧摇杆')]:
            text=text.replace('<<>'+a+'<>>','<<>'+z+'<>>')
        require(len(enc(text))==r['jp_bytes'],text)
    if text!=tr[key(r)]:
        revisions[key(r)]=text

menu={
(2,68):'没有可用的道具',(2,85):'下一位角色',(2,86):'上一位角色',(2,89):'选择队伍等级',
(2,115):'也可使用必杀技',(2,118):'２次连携',(2,119):'３次连携',(2,120):'６次连携',
(2,168):'<g>还没有乐谱碎片',(2,173):'新获得',(2,180):'还没有照片。',(2,181):'还没有道具。',
(2,182):r'登录状态已改变，\n即将返回标题画面。',
(2,58):'距升级还差',(2,108):'２个栏位',(2,109):'４个栏位',
(4,1):r'<l20><m2>只有行动时才会消耗时间。只要站着不动，计时就会暂停。\n因此，每次攻击后都可以从容地考虑下一步。',
(4,13):r'<l20><m2>关于反击。\n和防御一样，战斗中有时会出现反击提示。抓住时机按下反击键，就能打断敌人的动作，趁机发动攻击。',
(6,5):'破而后立 -选自《革命》-',(6,18):'半梦半醒之间',(6,41):'燃烧吧，摇滚！',
(6,44):'永无止境的分界线',(6,48):'不合常理的理论',(6,55):'微风执棒',
(6,60):'此处黄昏，彼处黎明',(6,62):'挥之不去的难堪'}
for (b,i),value in menu.items():
    revisions[exe,b,i]=value
from restore_controls import corrections, controls
restore=corrections(tr)
revisions.update(restore)
grouped=defaultdict(list)
for r in records:
    grouped[r['file'],r['blob']].append(r)
with zipfile.ZipFile(ROOT/'work/ui103/delta.zip') as z:
    hashes={row.split('\t')[0]:row.split('\t')[4] for row in z.read('manifest.tsv').decode().splitlines()}

def prior_path(f):
    if f==exe:
        return base/exe
    return Path('D:/TrustyBell-verify-v103' if f in ui['decoded'] else 'D:/TrustyBell-verify-v102')/f

report=dict(blocks=0,records=0,repaired=[],tutorials={},names=[],changes=[],decoded={})
buffers={}
load_blocks=load(AUDIT/'new_text_btx_capacity_manifest.json')['per_blob']
for (f,b),rs in grouped.items():
    before={r['id']:enc(tr[key(r)]) if key(r) in tr else bytes.fromhex(r['jp_hex']) for r in rs}
    dup=len(set(before.values()))!=len(before)
    if dup:
        report['repaired'].append([f,b])
    tut=f.startswith('btldata/script/tutorial/')
    off=rs[0]['btx_offset']
    sz=next(v['btx_total_bytes'] for v in load_blocks if v['file']==f and v['blob']==b)
    with prior_path(f).open('rb') as fp:
        fp.seek(off)
        buf=bytearray(fp.read(sz))
    blocks=parse_btx_strict(bytes(buf),0)['subblocks']
    h=blocks.pop('JPN ')
    require(h['entries']==before,str((f,b)))
    values=before.copy()
    for r in rs:
        k=key(r)
        if k in revisions:
            zh=revisions[k]
            require(tags(r['jp_text'] if k in restore else tr[k])==tags(zh),str(k))
            values[r['id']]=enc(zh)
            report['changes'].append([*k,tr[k],zh])
        if k in tr:
            require(controls(r['jp_text'])==controls(revisions.get(k,tr[k])),str(k))
        if tut and k in tr:
            require(tags(r['jp_text'])==tags(revisions.get(k,tr[k])),str(k))
    if dup or values!=before:
        if f not in buffers:
            raw=prior_path(f).read_bytes()
            require(digest(raw)==hashes[f],f)
            buffers[f]=bytearray(raw)
        start=h['str_pool_start']
        end=start+h['avail_pool_bytes']
        if tut:
            jp=(UNPACKED/f).read_bytes()
            require(buffers[f][:off]==jp[:off] and buffers[f][off+sz:]==jp[off+sz:],f)
            buf=bytearray(jp[off:off+sz])
            addresses=pointers(buf,h)
            for i,(sid,v) in enumerate(values.items()):
                pos=addresses[i]
                lim=(addresses+[end])[i+1]
                require(len(v)+1<=lim-pos,f+' '+str(sid)+' '+str(v))
                buf[pos:lim]=(v+b'\0').ljust(lim-pos,b'\0')
            report['tutorials'][f]=len(addresses)
        else:
            pos=start
            for i,v in enumerate(values.values()):
                require(pos+len(v)+1<=end,f)
                put32(buf,pointer_pos(h,i),pos-h['q'])
                buf[pos:pos+len(v)+1]=v+b'\0'
                pos+=len(v)+1
        buffers[f][off:off+sz]=buf
    new=parse_btx_strict(bytes(buf),0)['subblocks']
    nh=new.pop('JPN ')
    addresses=pointers(buf,nh)
    require(all(a<z for a,z in zip(addresses,addresses[1:])),str((f,b)))
    require(nh['entries']==values and new==blocks,f)
    report['blocks']+=1
    report['records']+=len(rs)

# Reuse the unused end of the read-only JPN menu pool, inside the mapped image.
x=buffers[exe]
old=(base/exe).read_bytes()
sections={s['name']:s for s in load(AUDIT/'xex_btx_and_sections_analysis.json')['pe_sections']}
ro=sections['.rdata']
rw=sections['.data']
def va(pos):
    require(ro['file_off']<=pos<ro['file_off']+ro['virtual_size'],'Read-only bounds')
    return ro['va']+pos-ro['file_off']

menu_off=grouped[exe,2][0]['btx_offset']
menu_before=parse_btx_strict(bytes(x),menu_off)['subblocks']
h=menu_before['JPN ']
pos=(h['str_pool_start']+h['actual_used_span']+3)&~3
limit=h['str_pool_start']+h['avail_pool_bytes']
require(va(limit-1)<rw['va'] and limit==h['sub_end'],'Pool fence')
start=pos
for t,full,compact in ui['compact']:
    num=next(r['id'] for r in grouped[exe,18] if r['jp_text']==t)
    slot=0x2fc280+4*num
    address=va(external[t])
    require(rw['file_off']<=slot<rw['file_off']+rw['raw_size']-4,'Table bounds')
    require(read32(old,slot)==read32(x,slot)==address and old.count(address.to_bytes(4,'big'))==1,t)
    require(old[external[t]:].split(b'\0',1)[0]==enc(compact),t)
    require(tr[exe,18,num]==full,t)
    raw=enc(full)+b'\0'
    require(pos+len(raw)<=limit,t)
    x[pos:pos+len(raw)]=raw
    put32(x,slot,va(pos))
    ref=read32(x,slot)-ro['va']+ro['file_off']
    require(x[ref:ref+len(raw)]==raw and ref==pos,t)
    report['names'].append(dict(id=num,full=full,prior=compact,slot=hex(slot),offset=hex(pos)))
    pos=(pos+len(raw)+3)&~3
require(len(report['names'])==8 and pos<=limit,'Names')
require(parse_btx_strict(bytes(x),menu_off)['subblocks']==menu_before,'Menu altered')
require(x[:ro['file_off']]==old[:ro['file_off']] and len(x)==len(old),'Header')
for s in sections.values():
    if s['is_exec']:
        a=s['file_off']
        require(x[a:a+s['raw_size']]==old[a:a+s['raw_size']],'Code changed')
report['pool']=dict(start=hex(start),used=pos-start,remaining=limit-pos)
require(report['blocks']==761 and report['records']==16744,'Inventory')
for f,buf in buffers.items():
    if f!=exe:
        i=next(i for i in range(0,len(toc),48) if toc[i:i+32].split(b'\0')[0].decode().lower().replace('\\','/')==f)
        require(toc[i+36]==3 and read32(toc,i+32)==len(buf),f)
    dest=(output if f==exe else rawdir)/f
    dest.parent.mkdir(parents=True,exist_ok=True)
    dest.write_bytes(buf)
    report['decoded'][f]=digest(buf)
(AUDIT/'ordered104.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
print(report['blocks'],report['records'],len(report['repaired']),report['tutorials'],report['pool'],len(report['changes']))
