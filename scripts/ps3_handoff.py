import json,re,shutil,unicodedata
from pathlib import Path as P
from collections import defaultdict,Counter
from difflib import SequenceMatcher
a=P('work/ps3_audit')
o=P('output/PS3_translation')
o.mkdir(exist_ok=True)
def j(f):return json.loads(P(f).read_text(encoding='utf-8-sig'))
def audit(n):return j('output/porting_audit/'+n+'.json')
def sid(f,b,i):return f.lower()+f'#text:{b}/JPN/{i}'
def key(x):return sid(x['file'],x['blob'],x['id'])
zh={x['stable_id'].lower().replace('/jpn/','/JPN/'):x['new_proofread'] for x in audit('release_proofread')['entries']}
for g,i,t,z in audit('ui103')['edits']:
 if g=='external':continue
 f,b=('default.xex',g) if type(g)==int else g.split('#')
 zh[sid(f,b,i)]=z
for f,b,i,old,z in audit('ordered104')['changes']:zh[sid(f,b,i)]=z
for i,z in [(55,'生命'),(58,'还需')]:zh[sid('default.xex',2,i)]=z
ctrl=re.compile(r'<<>|<>>|<[^>]+>|\\n|%[-+0-9.]*[disufxX]')
def norm(s):return re.sub(r'[\s、。，．！？!?,.―—…・「」『』（）()【】《》~～:：;；]+','',unicodedata.normalize('NFKC',ctrl.sub('',s)))
def grams(s):return {s[i:i+3] for i in range(len(s)-2)}
raw=defaultdict(list);loose=defaultdict(list);idx=defaultdict(set)
for x in j('work/jp_text_all.json')['records']:
 k=key(x);t=x['jp_text'];z=zh.get(k);n=norm(t)
 if not z or (t==z and not re.search(r"[一-鿿]",t)):continue
 r=(k,t,z);raw[t].append(r)
 if n:
  loose[n].append(r)
  if len(n)>=10:
   for g in grams(n):idx[g].add(n)
refs={x['stable_id']:x['cn_ps3'] for x in map(json.loads,P('output/text/trustybell_external_only_ref.jsonl').read_text(encoding='utf-8-sig').splitlines()) if x['cn_ps3']}
ps=j(a/'ps3_e_text_all.json')+[dict(file='EBOOT.elf',jp_text=x['jp'],**x) for x in j(a/'ps3_eboot_btx_all.json')['records']]
groups=defaultdict(list)
for x in ps:
 t=x['jp_text'];k=key(x);n=norm(t);f='default.xex' if x['file']=='EBOOT.elf' else x['file']
 row=dict(stable_id=k,jp=t,zh='')
 def rank(r):return (r[0]==sid(f,x['blob'],x['id']) and f!='default.xex',r[0].split('#')[0]==f,r[0].startswith('default.xex')==(f=='default.xex'))
 candidates=raw.get(t) or loose.get(n)
 reason='raw' if t in raw else 'normalized'
 if not candidates and len(n)>=10:
  hits=Counter(v for g in grams(n) for v in idx[g] if abs(len(n)-len(v))<=len(n)*.2)
  score,v=max(((SequenceMatcher(None,n,v,autojunk=False).ratio(),v) for v,_ in hits.most_common(8)),default=(0,''))
  if score>=.88:candidates=loose[v];reason='similar';row['similarity']=round(score,4)
 if candidates:
  src,jp,z=max(candidates,key=rank)
  choices={v[2] for v in candidates if rank(v)==rank((src,jp,z))}
  if jp==z:reason='unchanged_review'
  elif len(choices)>1:reason='ambiguous'
  elif ctrl.findall(t)!=ctrl.findall(z):reason='controls'
  elif re.search(r'(?<![a-zA-Z])(?:LB|RB|LT|RT|[ABXY])(?:键|按钮)|Xbox|<ib|<<>|[○△□×]|[ＬＲ][１２]',t+z,re.I):reason='buttons'
  group='exact' if reason=='raw' else 'fuzzy'
  row.update(source=src,reason=reason)
  if group=='exact':row['zh']=z
  else:row.update(reference_jp=jp,reference_zh=z,alternatives=sorted(choices-{z}))
 elif re.search(r'[ぁ-ヿ一-鿿々Ａ-Ｚａ-ｚ]|[a-zA-Z]{2,}',n) and t not in ('Ⅰ','Ⅱ','Ⅲ','Ⅳ','Ⅴ') and not re.fullmatch(r'[a-zA-Z]{1,5}\d+[a-zA-Z0-9_]*',n):
  group='retranslate'
  if k in refs:row['reference_zh']=refs[k]
 else:group='other'
 groups[group].append(row)
def save(name,data):
 p=o/(name+'.json');p.write_text(json.dumps(data,ensure_ascii=False,indent=1),encoding='utf8');assert j(p)==data
assert len(set(map(key,ps)))==len(ps)==sum(map(len,groups.values()))==18954
stats={}
for g,rows in groups.items():
 save(g,rows)
 stats[g]=dict(total=len(rows),unique=len({r['jp'] for r in rows}),eboot=sum(r['stable_id'].startswith('eboot') for r in rows),debug=sum('zzz01.e#' in r['stable_id'] for r in rows))
unique={}
for r in groups['retranslate']:
 u=unique.setdefault(r['jp'],dict(jp=r['jp'],zh='',locations=[]))
 u['locations'].append(r['stable_id'])
 if r.get('reference_zh'):u.setdefault('reference_zh',r['reference_zh'])
save('retranslate_unique',list(unique.values()))
save('stats',stats)
print(stats)
shutil.copyfile('../trustybell_translation_pack_edit/glossary_terms.tsv',o/'glossary_terms.tsv')

terms=(o/'glossary_terms.tsv').read_text(encoding='utf-8-sig').rstrip().splitlines()
for term in ['ユニゾン 齐奏','ラメント 悲叹','王家の鏡ラメント 王家之镜·悲叹','サブイ様 萨布伊大人','サブイ様教団 萨布伊大人教团','子犬のワルツ 小狗圆舞曲','キャラクターフォト 角色照片','Golby 戈尔比','Trt. 信赖','エネミー技 敌方技能']:
 jp,z=term.split()
 if not any(t.startswith(jp+'\t') for t in terms):terms.append(jp+'\t'+z+'\t')
(o/'glossary_terms.tsv').write_text('\n'.join(terms)+'\n',encoding='utf-8-sig')
save('glossary_terms',[dict(zip(terms[0].split('\t'),t.split('\t'))) for t in terms[1:]])
save('priority',[r for r in groups['retranslate'] if 'zzz01.e#' not in r['stable_id'] and not r['jp'].startswith('エネミー技')])
(o/'TRANSLATION_AGENT_PROMPT.md').write_text(r"""# 《信赖铃音》PS3 版简体中文翻译
采用现代中文 JRPG 对白风格。让玩家听得出谁在说话。波尔卡温柔而坚定，毕特活泼直率，肖邦沉静克制。保留音乐意象、幽默、迟疑和情绪转折，用自然口语，避免文言、武侠腔、网络梗和逐字硬译。系统提示简明，战斗教学先说操作再说结果。以 PS3 日文为准，保留 ○ × △ □、L1/R1 和 L2/R2 的实际映射。
先读 glossary_terms.tsv，长词优先。前 41 项沿用原名词表，新增项按本作既有用法和参考资料拟定，冲突需标记。状态栏 HP 用“生命”，说明正文用“生命值”，状态栏 Next 用“还需”。
按同一文件相邻 ID 理解上下文。只填 zh，保留 jp、stable_id 与其余字段，返回完整 UTF-8 JSON 数组。逐项保留原文所有尖括号指令、嵌套按键标记、字面 \n 和百分号参数的内容、顺序与数量。不可照抄参考译文中的控制符。相同台词在不同情境下可有不同译法。reference_zh 只供参考，检查语义、否定、数字和说话人。不要改动内部编号或擅自缩减信息。
""",encoding='utf8')
(o/'README.md').write_text("""先处理 priority.json，再复核 fuzzy.json。priority 是 retranslate.json 去除 zzz01.e 和敌方技能编号后的子集。retranslate_unique 仅供估算，按原文精确去重，locations 保留所有位置。请勿把这些子集重复导入。exact 为原文相同且有对应译文的候选，未验证最终排版。other 保留空串、符号和技术标识。模糊候选包括标记变化、同文多译、按键、未变化译文、规范化匹配及长句三字片段检索后相似度至少 0.88 的近似句。重译参考按外部 PS3 同位置取得，可能错位。仅覆盖 JPN BTX，未包含可执行文件散列字符串或图片。""",encoding='utf8')
print(len(terms)-1,len(j(o/'priority.json')))

