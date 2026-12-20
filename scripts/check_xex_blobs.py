import json
from collections import defaultdict

rows = [json.loads(ln) for ln in open(r"e:\Gemini\trustybell_analysis\output\text\trustybell_zh_jp_proofread_full.jsonl", encoding="utf-8")]
jp_b = defaultdict(list)
c360_b = defaultdict(list)
cps3_b = defaultdict(list)
for r in rows:
    if r["file"] != "default.xex": continue
    if r["jp"]: jp_b[r["blob"]].append((r["id"], r["jp"]))
    if r["cn_360"]: c360_b[r["blob"]].append((r["id"], r["cn_360"]))
    if r["cn_ps3"]: cps3_b[r["blob"]].append((r["id"], r["cn_ps3"]))

print("blob | JP_cnt | 360_cnt | PS3_cnt | JP[0..2]  ||  360[0..2]")
for b in sorted(set(jp_b) | set(c360_b) | set(cps3_b)):
    j = jp_b.get(b, [])
    c = c360_b.get(b, [])
    p = cps3_b.get(b, [])
    js = " / ".join(f"{i}:{t[:16]}" for i, t in j[:2])
    cs = " / ".join(f"{i}:{t[:16]}" for i, t in c[:2])
    print(f"{b:4d} | {len(j):6d} | {len(c):7d} | {len(p):7d} | {js:38s} || {cs}")
