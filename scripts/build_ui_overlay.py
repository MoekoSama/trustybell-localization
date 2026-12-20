"""Rebuild the JP UI overlay on the verified native-codec release."""
import re
import struct
import json
import zipfile
from pathlib import Path
from release_checks import AUDIT, ROOT, FONT, RELEASE, XEX, checked_text, digest, key, load, require, scan_btx_strict
from btx_strict import parse_btx_strict
from build_charmap_and_audit_text import encode_text_to_bytes
from decode_fonts_verified import parse_font

base = Path('D:/TrustyBell-JP-ZHCN-v1.0.2')
original = (base/'default.xex').read_bytes()
require(digest(original) == '71a0bcb411e8654d7932a20ebb4e323e7e11ffdc29699c8ced73c68c2dde08d9','Unexpected base')
require(digest((base/'index.vmtoc').read_bytes()) == load(AUDIT/'installed_release_v102.json')['toc_sha256'],'Unexpected index')
stock = XEX.read_bytes()
data = bytearray(original)
records = load(ROOT/'work/jp_text_all.json')['records']
tr = checked_text(records,load(RELEASE)['entries'])
lookup = {r['jp_text']:tr[key(r)] for r in records if r['file']=='default.xex' and key(r) in tr}
codes = {v['char']:int(k,16) for k,v in load(FONT/'new_charmap.json')['code_to_entry'].items()}
for name in ['p1.fnt','p1_g.fnt']:
    path = Path('D:/TrustyBell-verify-v102')/name
    require(path.read_bytes()==(FONT/name).read_bytes(),name)
    require(set(codes.values())==set(parse_font(path)['mbc_glyphs']), name)

labels = {47:'时间',48:'戈尔比',49:'队伍等级',51:'等级',55:'生命值',57:'经验值',58:'升级还需',
          69:'年龄',70:'最大生命值',71:'攻击',72:'信赖',73:'防御',74:'速度',
          141:'１号',142:'２号',143:'３号',206:'４号'}
labels.update({96+n:str(n)+'级' for n in range(1,7)})
music = {1:'请想起我',4:'你能复述那个梦吗？',5:'打破与重塑自我 -选自《革命》-',11:'飞越悬崖',
         13:'赌上我的信念',15:'你的真理，我的错误',16:'失衡',17:'干得好',18:'浅睡的两端',
         19:'映照天空，绽放生命',22:'休息之地',24:'忍耐与反抗',25:'片刻安宁',28:'被捕获的幻影',
         30:'地下暗谋',31:'发光的生命',32:'纵身跃入广阔平原',37:'流浪者的奇境',38:'不，我不想死啊！',
         39:'夺取增高神器',41:'摇滚与燃烧',44:'不息的分界',45:'心灵练习曲',47:'螺旋风暴',
         48:'无理之论',52:'疾射',53:'遥遥领先！',55:'微风指挥家',56:'心灵投影之旅',58:'无数生灵',
         60:'有人入夜，有人破晓',61:'潮起潮落',62:'挥之不去的难为情'}
shops = {i:'商店'+str(i+1) for i in range(16)}
changes = {2:labels,6:music,20:shops}
for (name,block,num),text in tr.items():
    if name=='default.xex' and 'HP' in text:
        changes.setdefault(block,{})[num] = text.replace(' HP','HP').replace('HP','生命值')
short = {'また会おう、小僧。':'回头见，小子。','しめて%dGだな。\nまた会おう、小僧。':'合起来一共%dG。\n回头见，小子。',
         'アレグレッド':'阿雷格雷托','サブイ様手帳':'萨布伊记事本','サブイ様糸電話':'萨布伊纸杯电话',
         'サブイ様の卵':'萨布伊的蛋','サブイ様認定書':'萨布伊认证书','ニードホグの牙':'尼德霍格之牙',
         '（欠番）聖母のパン':'（未用）圣母恩面包','（欠番）マドゥー':'（未用）双角盾刺',
         '（欠番）クレイモア':'（未用）苏格兰巨剑',
         'なんという美しさ、私には、つける値もないが…\n%dGで買い取ろう。':'真是美得不可方物，连我都不知该如何定价……\n就以%dG收下吧。'}
for r in records:
    if r['file']=='default.xex' and r['blob']==20:
        short[r['jp_text']]=shops[r['id']]

def encode(text):
    return encode_text_to_bytes(text,codes)

def controls(t):
    return re.findall(r'%[-+#0-9.*]*[a-zA-Z]|\n|<[^>]*>',t)

edits = []
spans = []
def rewrite(name, block, translations, original, data, spans):
    source = {r['id']:r for r in records if r['file']==name and r['blob']==block}
    offset = source[0]['btx_offset']
    before = parse_btx_strict(original,offset)['subblocks']
    jp = before.pop('JPN ')
    expected = jp['entries'].copy()
    pool = bytearray()
    pointers = {}
    q,start = jp['q'],jp['str_pool_start']
    for i,num in enumerate(expected):
        if num in translations:
            t = source[num]['jp_text']
            zh = translations[num]
            require(controls(tr.get(key(source[num]),t))==controls(zh),t)
            prior = tr.get(key(source[num]))
            require(expected[num] == (encode(prior) if prior else bytes.fromhex(source[num]['jp_hex'])),t)
            edits.append([block if name=='default.xex' else name+'#'+str(block),num,t,zh])
            expected[num] = encode(zh)
        value = expected[num]
        if value not in pointers:
            pointers[value] = start-q+len(pool)
            pool.extend(value+b'\0')
        struct.pack_into('>I',data,q+jp['etab']+8*i+4,pointers[value])
    require(len(pool)<=jp['avail_pool_bytes'],str(block))
    data[start:start+len(pool)] = pool
    spans.append((q+jp['etab'],start+len(pool)))
    after = parse_btx_strict(bytes(data),offset)['subblocks']
    require(after.pop('JPN ')['entries']==expected and after==before,str(block))
    print(block,len(translations),'free',jp['avail_pool_bytes']-len(pool))

for block, translations in changes.items():
    rewrite('default.xex',block,translations,original,data,spans)

# Include short names and kanji-only entries omitted by the older kana filter.
groups = [(0x4f9bc,0x50160),(0x64600,0x65fe0),(0x67254,0x672ac),
          (0x71da8,0x723a0),(0x72670,0x72670)]
seen = set()
for m in re.finditer(rb'(?<=\0)[^\0]+(?=\0)',original):
    pos = m.start()
    if not any(a<=pos<=b for a,b in groups) and not (0x672bc<=pos<=0x67c84):
        continue
    try:
        t = m[0].decode('cp932')
    except UnicodeError:
        continue
    if not re.search('[ぁ-龥]',t) or t=='（欠番）':
        continue
    zh = short.get(t,lookup.get(t.replace('\n','\\n'),'').replace('\\n','\n'))
    require(zh and controls(t)==controls(zh) and pos%4==0,hex(pos)+t)
    raw = encode(zh)
    require(len(raw)<=len(m[0]),t+' '+zh)
    require(stock[pos:m.end()]==m[0],t)
    data[pos:m.end()] = raw.ljust(len(m[0]),b'\0')
    spans.append((pos,m.end()))
    edits.append(['external',hex(pos),t,zh])
    seen.add(pos)
require({int(r['offset'],16) for r in load(AUDIT/'external_strings.json')}<=seen,'External omissions')
require(len([p for p in seen if 0x67254<=p<=0x672ac])==10,'Character names')
end = 0
for a,b in sorted(spans):
    require(end<=a and data[end:a]==original[end:a],hex(a))
    end=b
require(data[end:]==original[end:] and len(data)==len(original),'Unexpected change')
for group,pos,t,zh in edits:
    if group=='external':
        require(data[int(pos,16):int(pos,16)+len(encode(zh))+1]==encode(zh)+b'\0',pos)
require(len(scan_btx_strict(bytes(data))[0])==23,'BTX count')
print(len(seen),len(edits),digest(data))

stage = ROOT/'work/ui103'
stage.mkdir(exist_ok=True)
new_files = {'default.xex':(data,spans)}
event_changes = {}
for r in records:
    if r['jp_text'] in ('No.','No Message') and r['file']!='default.xex':
        event_changes.setdefault((r['file'],r['blob']),{})[r['id']] = '编号' if r['jp_text']=='No.' else '暂无消息'
require(len(event_changes)==3 and sum(map(len,event_changes.values()))==4,'Event scope')
for (name,block,num),text in tr.items():
    if name=='default.xex':
        continue
    phrase = text
    for old,new in [('这个Next标记','这个“下一位”标记'),('看准Next的显示','看准“下一位”标记'),
                    ('See you again','下次再见'),('会议记录No.215','第215号会议记录'),
                    ('会议记录No.352','第352号会议记录'),('No.%d的照片','%d号照片'),
                    ('眼罩Top 100','眼罩百强'),('就OK','就行'),('Boss ','头目'),('最终Boss','最终头目'),
                    ('EPNo','EP编号')]:
        phrase = phrase.replace(old,new)
    if phrase!=text:
        event_changes.setdefault((name,block),{})[num] = phrase
with zipfile.ZipFile(ROOT/'work/delta.zip') as old, zipfile.ZipFile(stage/'delta.zip','w',zipfile.ZIP_DEFLATED) as new:
    manifest = [s.split('\t') for s in old.read('manifest.tsv').decode().splitlines()]
    hashes = {r[0]:r[4] for r in manifest}
    for (name,block),translations in event_changes.items():
        prior = (Path('D:/TrustyBell-verify-v102')/name).read_bytes()
        require(digest(prior)==hashes[name],name)
        out,regions = new_files.get(name,(bytearray(prior),[]))
        prior = bytes(out)
        rewrite(name,block,translations,prior,out,regions)
        a,b = regions[-1]
        require(len(out)==len(prior) and out[:a]==prior[:a] and out[b:]==prior[b:],name)
        new_files[name]=(out,regions)
    for row in manifest:
        name = row[0]
        delta = bytearray(old.read(name))
        if name in new_files:
            out,regions = new_files[name]
            require(len(out)==int(row[2]),name)
            for a,b in regions:
                delta.extend(struct.pack('<ii',a,b-a))
                delta.extend(out[a:b])
            row[4] = digest(out)
        new.writestr(name,delta)
    new.writestr('manifest.tsv','\n'.join('\t'.join(row) for row in manifest))
report = dict(edits=edits, fixed_slots=len(seen), changed_slots=sum(data[a:b]!=original[a:b] for a,b in spans if a in seen),
              decoded={name:digest(buf) for name,(buf,_) in new_files.items()},
              compact=[(k,lookup[k],v) for k,v in short.items() if k in lookup and lookup[k]!=v])
(AUDIT/'ui103.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
print(len(edits),report['changed_slots'],report['compact'])
