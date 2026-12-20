"""Stage 3: Byte-level & visual audit of PS3 JP Reprise p1.fnt & p1_g.fnt vs:
1. Xbox 360 JP original p1.fnt & p1_g.fnt (BC & MBC diff, extra glyphs, controller icons!)
2. Our rebuilt hand-drawn Xbox 360 p1.fnt & p1_g.fnt (3,444 MBC slots)
3. Exact coverage of ALL PS3 .e Japanese characters + whether our 3,444-slot hand-drawn font
   can be directly adapted to PS3 by merging PS3's BC + PS3's extra MBC slots!
"""
import json
import os
import sys
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from decode_fonts_verified import parse_font, decode_glyph, verify_all_glyphs

PS3_P1 = r"e:\Gemini\trustybell_analysis\work\ps3_audit\ps3_p1.fnt"
PS3_G = r"e:\Gemini\trustybell_analysis\work\ps3_audit\ps3_p1_g.fnt"
X360_P1 = r"E:\Gemini\TrustyBell-PendingCleanup\work\jp_unpacked\p1.fnt"
X360_G = r"E:\Gemini\TrustyBell-PendingCleanup\work\jp_unpacked\p1_g.fnt"
NEW_P1 = r"e:\Gemini\trustybell_analysis\output\font_rebuild\p1.fnt"
NEW_G = r"e:\Gemini\trustybell_analysis\output\font_rebuild\p1_g.fnt"
OUT_DIR = r"e:\Gemini\trustybell_analysis\work\ps3_audit"


def raw_glyph(pf, code, is_bc):
    gmap = pf["bc_glyphs"] if is_bc else pf["mbc_glyphs"]
    o = gmap[code]
    d = pf["data"]
    w, h = d[o + 2], d[o + 3]
    return d[o:o + 4 + ((w >> 2) + 1) * h]


def compare_pair(label, ps3_path, x360_path, new_path):
    p3 = parse_font(ps3_path)
    p360 = parse_font(x360_path)
    pnew = parse_font(new_path)
    verify_all_glyphs(p3, f"PS3_{label}")

    hdr_match = (p3["cell_w"] == p360["cell_w"] and p3["cell_h"] == p360["cell_h"] and p3["pal"] == p360["pal"])
    # Compare BC section
    bc_ps3 = set(p3["bc_glyphs"].keys())
    bc_360 = set(p360["bc_glyphs"].keys())
    bc_only_ps3 = sorted(bc_ps3 - bc_360)
    bc_only_360 = sorted(bc_360 - bc_ps3)
    bc_changed = sorted(c for c in (bc_ps3 & bc_360) if raw_glyph(p3, c, True) != raw_glyph(p360, c, True))

    # Compare MBC section
    mbc_ps3 = set(p3["mbc_codes"])
    mbc_360 = set(p360["mbc_codes"])
    mbc_new = set(pnew["mbc_codes"])
    mbc_only_ps3 = sorted(mbc_ps3 - mbc_360)
    mbc_only_360 = sorted(mbc_360 - mbc_ps3)
    mbc_changed = sorted(c for c in (mbc_ps3 & mbc_360) if raw_glyph(p3, c, False) != raw_glyph(p360, c, False))
    mbc_ps3_extra_vs_new = sorted(c for c in mbc_only_ps3 if c in mbc_new)

    def decode_code(c):
        try:
            return bytes([(c >> 8) & 0xFF, c & 0xFF]).decode("cp932")
        except Exception:
            return f"0x{c:04X}"

    print(f"\n=== FONT DIFF: {label} ===")
    print(f"  Header exact match (48x48, pal={p3['pal']}): {hdr_match}")
    print(f"  Sizes: PS3={len(p3['data']):,} B | 360={len(p360['data']):,} B | RebuiltZH={len(pnew['data']):,} B")
    print(f"  BC  : PS3={len(bc_ps3)}, 360={len(bc_360)}, PS3-only={[hex(c) for c in bc_only_ps3]}, 360-only={[hex(c) for c in bc_only_360]}, changed_bytes={[hex(c) for c in bc_changed]}")
    print(f"  MBC : PS3={len(mbc_ps3)}, 360={len(mbc_360)}, RebuiltZH={len(mbc_new)}")
    print(f"        PS3-only MBC ({len(mbc_only_ps3)}): {[(hex(c), decode_code(c)) for c in mbc_only_ps3]}")
    print(f"        360-only MBC ({len(mbc_only_360)}): {[(hex(c), decode_code(c)) for c in mbc_only_360]}")
    print(f"        Changed MBC between PS3 & 360 ({len(mbc_changed)}): {[hex(c) for c in mbc_changed[:20]]}")
    print(f"        PS3-only MBC codes colliding with RebuiltZH custom slots: {len(mbc_ps3_extra_vs_new)} -> {[hex(c) for c in mbc_ps3_extra_vs_new]}")

    return {
        "label": label,
        "header_match": hdr_match,
        "ps3_bytes": len(p3["data"]),
        "x360_bytes": len(p360["data"]),
        "rebuilt_zh_bytes": len(pnew["data"]),
        "bc_ps3_count": len(bc_ps3),
        "bc_360_count": len(bc_360),
        "bc_only_ps3": [hex(c) for c in bc_only_ps3],
        "bc_only_360": [hex(c) for c in bc_only_360],
        "bc_changed": [hex(c) for c in bc_changed],
        "mbc_ps3_count": len(mbc_ps3),
        "mbc_360_count": len(mbc_360),
        "mbc_rebuilt_zh_count": len(mbc_new),
        "mbc_only_ps3": [{"hex": f"{c:04X}", "char": decode_code(c)} for c in mbc_only_ps3],
        "mbc_only_360": [{"hex": f"{c:04X}", "char": decode_code(c)} for c in mbc_only_360],
        "mbc_changed_count": len(mbc_changed),
        "mbc_changed_sample": [f"{c:04X}" for c in mbc_changed[:20]],
        "mbc_ps3_only_colliding_with_rebuilt_zh": [f"{c:04X}" for c in mbc_ps3_extra_vs_new],
    }, p3, p360, bc_only_ps3 + bc_changed, mbc_only_ps3 + mbc_changed


def main():
    r1, p3_1, p360_1, bc_diff1, mbc_diff1 = compare_pair("p1.fnt", PS3_P1, X360_P1, NEW_P1)
    r2, p3_2, p360_2, bc_diff2, mbc_diff2 = compare_pair("p1_g.fnt", PS3_G, X360_G, NEW_G)

    # Render visual sheet of ALL PS3-extra or PS3-changed BC & MBC glyphs!
    lbl = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 16)
    items = []
    for c in sorted(set(bc_diff1)):
        items.append(("p1 BC", c, True, p3_1, p360_1))
    for c in sorted(set(mbc_diff1)):
        items.append(("p1 MBC", c, False, p3_1, p360_1))
    for c in sorted(set(bc_diff2)):
        items.append(("p1_g BC", c, True, p3_2, p360_2))
    for c in sorted(set(mbc_diff2)):
        items.append(("p1_g MBC", c, False, p3_2, p360_2))

    if items:
        cols = min(16, max(8, len(items)))
        rows = (len(items) + cols - 1) // cols
        canvas = Image.new("RGB", (cols * 56 + 16, rows * 76 + 40), (18, 20, 28))
        dr = ImageDraw.Draw(canvas)
        dr.text((8, 8), f"PS3-only / PS3-changed glyphs vs Xbox 360 ({len(items)} items)", fill=(255, 220, 120), font=lbl)
        for i, (tag, c, is_bc, p3, _) in enumerate(items):
            cx = 8 + (i % cols) * 56
            cy = 34 + (i // cols) * 76
            gmap = p3["bc_glyphs"] if is_bc else p3["mbc_glyphs"]
            if c in gmap:
                g, _ = decode_glyph(p3["data"], gmap[c])
                canvas.paste(g.convert("RGB"), (cx, cy))
            dr.rectangle([cx, cy, cx + 47, cy + 47], outline=(55, 65, 85))
            dr.text((cx, cy + 50), f"{c:04X}", fill=(180, 210, 255), font=lbl)
        out_png = os.path.join(OUT_DIR, "ps3_extra_glyphs_diff.png")
        canvas.save(out_png)
        print(f"\nSaved visual diff sheet: {out_png}")

    out_json = os.path.join(OUT_DIR, "ps3_font_audit.json")
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump({"p1": r1, "p1_g": r2}, f, ensure_ascii=False, indent=2)
    print(f"Saved {out_json}")


if __name__ == "__main__":
    main()
