import json
import os
from collections import Counter

WORK = r"e:\Gemini\trustybell_analysis\work\charmap"
data = json.load(open(os.path.join(WORK, "recovered_charmap_v2.json"), encoding="utf-8"))
by_code = {r["code"]: r for r in data}

# Visual audit fixes verified directly on audit_v2_p0..p4.png!
MANUAL_FIXES = {
    0x84d3: "贪",
    0x84d4: "贫",
    0x84d5: "购",
    0x8554: "丢",
    0x87e1: "四",
    0x884f: "堆",
    0x8853: "塌",
    0x8862: "壶",
    0x9873: "娜",
    0x9874: "娴",
    0x9886: "孢",
    0x9d60: "牺",
    0x9dad: "疗",
    0x9dae: "疙",
    0x9ee3: "缀",
    0x9efc: "羚",
    0x9f40: "羞",
    0x9fa5: "船",
    0xe49d: "茉",
    0xeaa2: "瑤",
    0xf8ab: "陶",
    0xf991: "惑",
    0xf998: "暧",
    0xf9b4: "鵺",
    0xf9b6: "扳",
    0xf9f6: "遣",
    0xf9f9: "钓",
}

for code, ch in MANUAL_FIXES.items():
    old = by_code[code]["char"]
    by_code[code]["char"] = ch
    by_code[code]["ord"] = ord(ch)
    by_code[code]["manual_verified"] = f"{old}->{ch}"

# Check duplicates now!
cnt = Counter(r["char"] for r in data)
dups = {ch: c for ch, c in cnt.items() if c > 1}
print(f"Remaining duplicates across all 2,703 codes: {len(dups)} -> {dups}")
for ch in dups:
    hits = [r for r in data if r["char"] == ch]
    for h in hits:
        print(f"  DUP {ch}: {h['code_hex']} run={h['run']} sc={h['score']} top5={h['top5']}")

# Check monotonicity within each run!
added_codes = [r["code"] for r in data]
runs = {
    "main": [c for c in added_codes if 0x84fd <= c <= 0x9ffc]
          + [c for c in added_codes if 0x8397 <= c <= 0x84fc]
          + [c for c in added_codes if 0x81ad <= c <= 0x82fc]
          + [c for c in added_codes if 0xf840 <= c <= 0xf97e],
    "E": [c for c in added_codes if 0xf980 <= c <= 0xf9b4],
    "F": [c for c in added_codes if 0xf9b5 <= c <= 0xf9b7],
    "G": [c for c in added_codes if 0xf9b8 <= c <= 0xfa41],
    "H": [c for c in added_codes if 0xfa42 <= c <= 0xfa4e],
}

print("\nMonotonicity check per run:")
for rname, clist in runs.items():
    viols = []
    for i in range(1, len(clist)):
        r0 = by_code[clist[i - 1]]
        r1 = by_code[clist[i]]
        if r1["ord"] <= r0["ord"]:
            viols.append((i, r0["code_hex"], r0["char"], hex(r0["ord"]), r1["code_hex"], r1["char"], hex(r1["ord"])))
    print(f"  [{rname}] len={len(clist)} violations={len(viols)}")
    for v in viols:
        print("    VIOL:", v)

# Inspect neighbors around 0x9b66 just to confirm 日 vs 曰!
print("\nNeighbors around 0x9b66:")
for c in range(0x9b60, 0x9b6d):
    if c in by_code:
        r = by_code[c]
        print(f"  {r['code_hex']}: {r['char']} (U+{r['ord']:04X}) sc={r['score']} top3={r['top5'][:3]}")

# Save final charmap!
out_final = os.path.join(WORK, "charmap_final.json")
with open(out_final, "w", encoding="utf-8") as f:
    json.dump({f"0x{r['code']:04x}": r["char"] for r in data}, f, ensure_ascii=False, indent=1)
print(f"\nSaved {out_final} ({len(data)} mappings)")
