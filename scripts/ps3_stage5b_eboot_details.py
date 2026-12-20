"""Stage 5b: Inspect PS3 EBOOT.elf Blob 0 menu IDs, non-BTX external string table (0x494600..0x4A2580),
and print exact samples of PS3-new EBOOT strings + 1.39 reference mapping by blob content."""
import json
import re
import struct

ELF_PATH = r"e:\Gemini\trustybell_analysis\work\ps3_audit\EBOOT.elf"
AUDIT_JSON = r"e:\Gemini\trustybell_analysis\work\ps3_audit\ps3_eboot_audit.json"
TEXT_JSON = r"e:\Gemini\trustybell_analysis\work\ps3_audit\ps3_eboot_btx_all.json"
EXT_REF_JSONL = r"e:\Gemini\trustybell_analysis\output\text\trustybell_external_only_ref.jsonl"

elf = open(ELF_PATH, "rb").read()
audit = json.load(open(AUDIT_JSON, encoding="utf-8"))
btx_all = json.load(open(TEXT_JSON, encoding="utf-8"))

# 1. Print Blob 0 menu labels around IDs 45..80 and ALL 14 PS3-new Blob 0 strings + Blob 5 (all 20) + Blob 20/21!
print("=== BLOB 0 (MENU LABELS) KEY IDs (45..80) ===")
for r in btx_all["records"]:
    if r["blob"] == 0 and (45 <= r["id"] <= 80 or r["status"] == "PS3_NEW_OR_EDITED"):
        print(f"  b0#{r['id']:3d} [{r['status']:18s}]: {r['jp']}")

print("\n=== BLOB 5 (PS3 NEW 20 STRINGS) & BLOB 20/21 NEW ===")
for r in btx_all["records"]:
    if (r["blob"] == 5) or (r["blob"] in (20, 21, 22) and r["status"] == "PS3_NEW_OR_EDITED"):
        print(f"  b{r['blob']}#{r['id']:3d}: {r['jp']}")

# 2. Scan clean Shift-JIS external string table around 0x494600..0x4A2580!
print("\n=== EXTERNAL NON-BTX STRING REGION (0x494000..0x4A2580) ===")
ext_strs = []
pos = 0x494000
end_reg = 0x4A2580
while pos < end_reg:
    z = elf.find(b"\x00", pos, end_reg)
    if z < 0:
        break
    if z - pos >= 2:
        raw = elf[pos:z]
        try:
            s = raw.decode("cp932")
            if re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", s):
                # Next non-zero byte offset = max slot capacity!
                nxt = z + 1
                while nxt < end_reg and elf[nxt] == 0:
                    nxt += 1
                ext_strs.append({"off": hex(pos), "va": hex(pos + 0x10000), "len": len(raw), "slot_cap": nxt - pos - 1, "text": s})
        except Exception:
            pass
    pos = z + 1
print(f"External Japanese strings in 0x494000..0x4A2580: {len(ext_strs)}")
print("First 20:", [(x["off"], x["len"], x["slot_cap"], x["text"]) for x in ext_strs[:20]])
print("Last 15:", [(x["off"], x["len"], x["slot_cap"], x["text"]) for x in ext_strs[-15:]])

# 3. Check 1.39 external ref for default.xex by text/id (ignoring blob index reorder!)
ext_139_xex = []
with open(EXT_REF_JSONL, encoding="utf-8") as f:
    for line in f:
        o = json.loads(line)
        if o.get("file", "").lower() == "default.xex" and o.get("cn_ps3"):
            ext_139_xex.append(o)
print(f"\n1.39 default.xex cn_ps3 entries: {len(ext_139_xex)} | blob distribution: ", end="")
from collections import Counter
print(Counter(o["blob"] for o in ext_139_xex))
print("  Samples:", [(o["blob"], o["id"], o["cn_ps3"][:30]) for o in ext_139_xex[:8]])

# 4. Exact Status UI layout geometry search (Xbox 360 had (200, 55, 790, 130, 40, 40, 0, 40, -1, 1)!)
print("\n=== 4. STATUS UI LAYOUT GEOMETRY SEARCH ===")
exact_row = struct.pack(">10i", 200, 55, 790, 130, 40, 40, 0, 40, -1, 1)
idx = elf.find(exact_row)
print(f"Exact Xbox 360 HP row (200,55,790,130,40,40,0,40,-1,1) in PS3 EBOOT.elf: {hex(idx) if idx >= 0 else 'NOT FOUND'}")
if idx >= 0:
    for k in range(-2, 8):
        r = struct.unpack_from(">10i", elf, idx + 40 * k)
        print(f"  row[{k:+d}] @ {hex(idx+40*k)} (VA {hex(idx+40*k+0x10000)}): {r}")
else:
    # Search for (200, 55) or (200, 51) at 4-byte alignment
    for probe_id in (55, 51):
        pat = struct.pack(">2i", 200, probe_id)
        p = 0
        hits = []
        while True:
            i = elf.find(pat, p)
            if i < 0:
                break
            if i % 4 == 0 and i + 40 <= len(elf):
                r = struct.unpack_from(">10i", elf, i)
                if 0 <= r[2] <= 1280 and 0 <= r[3] <= 720 and 16 <= r[4] <= 600 and 16 <= r[5] <= 200:
                    hits.append((hex(i), hex(i + 0x10000), r))
            p = i + 4
        print(f"  General (200, {probe_id}, x, y, w, h) hits: {hits}")

print("\n=== 5. EXACT PS3 STATUS LAYOUT TABLE @ 0x45150c ===")
p0 = 0x45150c
for k in range(0, 10):
    r = struct.unpack_from(">10i", elf, p0 + 40 * k)
    print(f"  row[{k:2d}] @ {hex(p0+40*k)} (VA {hex(p0+40*k+0x10000)}): {r}")


