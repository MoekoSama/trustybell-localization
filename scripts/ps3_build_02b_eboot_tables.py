"""Inspect PS3 EBOOT.elf save/load layout (around 0x467c94), menu header blocks (around 0x450000..0x456000),
and audit all 431 external item slots (0x778c88) for byte-capacity overflows + available free .rodata tail!"""
import json
import struct
import sys

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from btx_strict import scan_btx_strict
from build_charmap_and_audit_text import encode_text_to_bytes

ELF_PATH = r"e:\Gemini\trustybell_analysis\work\ps3_audit\EBOOT.elf"
AUDIT_01 = r"e:\Gemini\trustybell_analysis\work\ps3_build\audit_01_full.json"
PS3_TRANS_DIR = r"e:\Gemini\trustybell_analysis\output\PS3_translation"
CHARMAP_JSON = r"e:\Gemini\trustybell_analysis\output\font_rebuild\new_charmap.json"

elf = open(ELF_PATH, "rb").read()
cm = json.load(open(CHARMAP_JSON, encoding="utf-8"))
ch2code = {v["char"]: int(k, 16) for k, v in cm["code_to_entry"].items()}
for x in json.load(open(AUDIT_01, encoding="utf-8"))["charset"]["missing_chars"]:
    ch2code[x["char"]] = 0x889F

# Load filled PS3 EBOOT Blob 14 (431 item names) + Blob 0 + Blob 15 (16 shops)
b14_zh = {}
for fn in ("exact.json", "fuzzy.json", "priority.json"):
    for r in json.load(open(f"{PS3_TRANS_DIR}/{fn}", encoding="utf-8")):
        sid = r["stable_id"]
        if sid.startswith("eboot.elf#text:14/JPN/") and r.get("zh"):
            b14_zh[int(sid.split("/")[-1])] = r["zh"]

# 1. Check all 431 external item pointers at 0x778c88!
ptab = 0x778c88
ext_fits = 0
ext_over = []
ext_unmapped = 0
for k in range(431):
    va = struct.unpack_from(">I", elf, ptab + 4 * k)[0]
    foff = va - 0x10000
    z = elf.find(b"\x00", foff, foff + 128)
    jp = elf[foff:z].decode("cp932")
    # Compute true slot cap (until next non-zero or next pointer target)
    nxt = z + 1
    while nxt < foff + 128 and elf[nxt] == 0:
        nxt += 1
    # Check alignment padding: next item starts at 8-byte aligned offset!
    cap = nxt - foff - 1
    zh = b14_zh.get(k)
    if not zh:
        ext_unmapped += 1
        continue
    eb = encode_text_to_bytes(zh, ch2code)
    if len(eb) <= cap:
        ext_fits += 1
    else:
        ext_over.append((k, hex(ptab + 4 * k), hex(foff), cap, len(eb), jp, zh))

print(f"=== 1. EXTERNAL 431 ITEM POINTER TABLE @ 0x778c88 ===")
print(f"Mapped from Blob 14: {ext_fits + len(ext_over)}/431 | Unmapped: {ext_unmapped} | Fits in-place: {ext_fits} | Needs pointer retarget: {len(ext_over)}")
for row in ext_over:
    print(f"  [RETARGET] item#{row[0]:3d} ptr@{row[1]} str@{row[2]} cap={row[3]} need={row[4]}: {row[5]} -> {row[6]}")

# Check free tail inside Blob 0 / Blob 13 / Blob 14 unused JPN pool OR unused zero padding in .rodata!
blobs, _ = scan_btx_strict(elf)
for bi in (0, 3, 13, 14):
    jp_blk = blobs[bi]["subblocks"]["JPN "]
    free_tail = jp_blk["avail_pool_bytes"] - jp_blk["actual_used_span"]
    print(f"  Blob {bi:2d} @ {hex(blobs[bi]['offset'])}: JPN avail={jp_blk['avail_pool_bytes']} used={jp_blk['actual_used_span']} free_after_orig={free_tail} B")

# Also check if 0x4A2580..0x50E780 (Section 14 .rodata, size 0x6C200) or end of Section 13 has large zero tail!
for sec_name, s0, s1 in [("sec13_rodata", 0x3FC9A0, 0x4A2550), ("sec14_rodata", 0x4A2580, 0x50E780)]:
    # Find trailing zero run
    tz = 0
    for pos in range(s1 - 1, s0 - 1, -1):
        if elf[pos] == 0:
            tz += 1
        else:
            break
    print(f"  {sec_name} ({hex(s0)}..{hex(s1)}) trailing zero bytes: {tz}")

# 2. Inspect save-slot float layouts around 0x467c94!
print("\n=== 2. SAVE-SLOT LAYOUTS AROUND 0x467c94 ===")
for k in range(-2, 8):
    off = 0x467c94 + k * 56
    vals = struct.unpack_from(">14f", elf, off)
    print(f"  slot[{k:+d}] @ {hex(off)}: {[round(v, 1) for v in vals]}")

# Check save hints after 0x467c94
print("\n=== 3. SEARCH FOR MENU LAYOUTS (kind=200, id=57 '戻る' or id=56 'コマンド選択') ===")
# In Blob 0: 57='戻る', 56='コマンド選択', 58='決定して戻る', 63='決定', 68='タブ変更', 69='ページ変更'
for tid, name in [(57, "戻る"), (68, "タブ変更"), (69, "ページ変更")]:
    pat = struct.pack(">2i", 200, tid)
    p = 0
    hits = []
    while True:
        i = elf.find(pat, p)
        if i < 0:
            break
        if i % 4 == 0 and i + 40 <= len(elf):
            r = struct.unpack_from(">10i", elf, i)
            if -500 <= r[2] <= 1280 and -100 <= r[3] <= 720 and 0 < r[4] <= 1000:
                hits.append((hex(i), r))
        p = i + 4
    print(f"  (200, {tid} '{name}') hits: {len(hits)}")
    for h in hits[:12]:
        print(f"    @ {h[0]}: x={h[1][2]} y={h[1][3]} w={h[1][4]} h={h[1][5]} font={h[1][7]} full={h[1]}")
