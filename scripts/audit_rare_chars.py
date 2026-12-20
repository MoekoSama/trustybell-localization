"""Find EVERY slot in charmap_final.json that maps to a rare (non-GB2312-L1) char
or has a close runner-up, and render a compact audit contact sheet with context words!"""
import json
import os
import sys
from collections import Counter
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from decode_fonts_verified import parse_font, decode_glyph

WORK = r"e:\Gemini\trustybell_analysis\work\charmap"
v2 = json.load(open(os.path.join(WORK, "recovered_charmap_v2.json"), encoding="utf-8"))
cm_final = json.load(open(os.path.join(WORK, "charmap_final.json"), encoding="utf-8"))
c2ch = {int(k, 16): v for k, v in cm_final.items()}

# Build GB2312 Level-1 set (3,755 most common Simplified Chinese characters: B0A1..D7F9)
gb_l1 = set()
for b1 in range(0xB0, 0xD8):
    for b2 in range(0xA1, 0xFF):
        if b1 == 0xD7 and b2 > 0xF9:
            continue
        try:
            c = bytes([b1, b2]).decode("gb2312")
            if len(c) == 1:
                gb_l1.add(c)
        except Exception:
            pass
print(f"GB2312 Level-1 size: {len(gb_l1)}")

# Count actual usage frequency of every char in decoded 360+PS3 text & collect a sample word around it!
rows = [json.loads(ln) for ln in open(r"e:\Gemini\trustybell_analysis\output\text\trustybell_zh_jp_proofread_full.jsonl", encoding="utf-8")]
char_freq = Counter()
char_ctx = {}
for r in rows:
    for txt in (r["cn_360"], r["cn_ps3"]):
        if not txt:
            continue
        for i, ch in enumerate(txt):
            char_freq[ch] += 1
            if ch not in char_ctx:
                s = max(0, i - 4)
                e = min(len(txt), i + 5)
                char_ctx[ch] = txt[s:e].replace("\n", " ")

# Find ALL codes in charmap_final where char is NOT in GB2312-L1 (or top1-top2 margin < 0.025)
suspects = []
for r in v2:
    code = r["code"]
    ch = c2ch[code]
    margin = r["top5"][0][1] - r["top5"][1][1]
    is_l1 = ch in gb_l1 or ord(ch) < 0x4E00
    if (not is_l1) or margin < 0.025:
        suspects.append({
            "code": code,
            "code_hex": f"0x{code:04x}",
            "char": ch,
            "is_l1": is_l1,
            "freq": char_freq.get(ch, 0),
            "score": r["score"],
            "margin": round(margin, 4),
            "top5": r["top5"],
            "ctx": char_ctx.get(ch, ""),
        })

print(f"Total non-L1 or margin<0.025 suspects: {len(suspects)}")
# Print the ones that are NOT in GB2312-L1 sorted by usage frequency descending!
non_l1 = [s for s in suspects if not s["is_l1"]]
non_l1.sort(key=lambda x: -x["freq"])
print(f"\n=== ALL {len(non_l1)} non-GB2312-L1 mapped characters (sorted by frequency) ===")
for s in non_l1:
    print(f"  {s['code_hex']} {s['char']} (U+{ord(s['char']):04X}) freq={s['freq']:4d} sc={s['score']:.3f} top3={s['top5'][:3]} ctx={s['ctx']!r}")

# Also print close-margin L1 characters sorted by margin ascending (top 80)
close_l1 = [s for s in suspects if s["is_l1"]]
close_l1.sort(key=lambda x: x["margin"])
print(f"\n=== Top 60 tightest-margin GB2312-L1 characters ===")
for s in close_l1[:60]:
    print(f"  {s['code_hex']} {s['char']} freq={s['freq']:4d} sc={s['score']:.3f} m={s['margin']:.4f} top3={s['top5'][:3]} ctx={s['ctx']!r}")

# Render contact sheets for ALL non-L1 characters so we visually verify 100% of them!
mps3_p1 = parse_font(r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\p1.fnt")
mps3_g = parse_font(r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\p1_g.fnt")
lbl_font = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 14)

to_draw = non_l1 + close_l1[:60]
per_page = 80
for page in range((len(to_draw) + per_page - 1) // per_page):
    chunk = to_draw[page * per_page:(page + 1) * per_page]
    cols = 8
    cw, ch_px = 128, 70
    rows_n = (len(chunk) + cols - 1) // cols
    im = Image.new("RGB", (cols * cw, rows_n * ch_px), (20, 20, 20))
    dr = ImageDraw.Draw(im)
    for k, s in enumerate(chunk):
        gx, gy = (k % cols) * cw, (k // cols) * ch_px
        g1, _ = decode_glyph(mps3_p1["data"], mps3_p1["mbc_glyphs"][s["code"]])
        g2, _ = decode_glyph(mps3_g["data"], mps3_g["mbc_glyphs"][s["code"]])
        im.paste(g1.convert("RGB"), (gx + 2, gy + 20))
        im.paste(g2.convert("RGB"), (gx + 54, gy + 20))
        dr.text((gx + 2, gy + 1), f"{s['code_hex'][2:]}:{s['char']} f={s['freq']}", fill=(120, 255, 160) if s["is_l1"] else (255, 180, 80), font=lbl_font)
    sp = os.path.join(WORK, f"rare_audit_p{page}.png")
    im.save(sp)
    print(f"Saved {sp} ({len(chunk)} glyphs)")
