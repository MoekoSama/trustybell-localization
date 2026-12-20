"""PS3 Build Stage 02:
1. Split the 81 missing PS3 characters into:
   - authentic Kanji already present in original PS3 p1.fnt / p1_g.fnt (render check sheet!)
   - truly missing SC characters needing Nano Banana hand-drawn synthesis (build 7x7 guide grid!)
2. Deep-scan EBOOT.elf for:
   - Non-BTX external item/weapon/accessory table around 0x47c020 + its pointer table!
   - Save/load combined-level float table & menu header layout tables (equivalent to Xbox 360 v1.0.4c)!
"""
import json
import os
import re
import struct
import sys
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from decode_fonts_verified import parse_font, decode_glyph

AUDIT_JSON = r"e:\Gemini\trustybell_analysis\work\ps3_build\audit_01_full.json"
PS3_P1 = r"e:\Gemini\trustybell_analysis\work\ps3_audit\ps3_p1.fnt"
PS3_P1G = r"e:\Gemini\trustybell_analysis\work\ps3_audit\ps3_p1_g.fnt"
FONT_P1 = r"e:\Gemini\trustybell_analysis\output\font_rebuild\p1.fnt"
FONT_P1G = r"e:\Gemini\trustybell_analysis\output\font_rebuild\p1_g.fnt"
ELF_PATH = r"e:\Gemini\trustybell_analysis\work\ps3_audit\EBOOT.elf"
OUT_HD_DIR = r"e:\Gemini\trustybell_analysis\work\ps3_build\handdrawn"
OUT_JSON = r"e:\Gemini\trustybell_analysis\work\ps3_build\audit_02_fonts_and_eboot.json"

GRID_N = 7
CELL = 192
SIZE = GRID_N * CELL


def draw_red_grid(img_rgb: Image.Image):
    dr = ImageDraw.Draw(img_rgb)
    col = (110, 0, 0)
    for i in range(GRID_N + 1):
        p = min(SIZE - 1, i * CELL)
        dr.line([(p, 0), (p, SIZE - 1)], fill=col, width=2)
        dr.line([(0, p), (SIZE - 1, p)], fill=col, width=2)


def upscale_glyph_48_to_192(g48: Image.Image) -> Image.Image:
    up = g48.resize((168, 168), Image.Resampling.BICUBIC)
    canvas = Image.new("L", (CELL, CELL), 0)
    canvas.paste(up, (12, 12))
    return canvas


def main():
    os.makedirs(OUT_HD_DIR, exist_ok=True)
    audit = json.load(open(AUDIT_JSON, encoding="utf-8"))
    missing = [x["char"] for x in audit["charset"]["missing_chars"]]

    ps3_p1 = parse_font(PS3_P1)
    ps3_g = parse_font(PS3_P1G)

    # Map CP932 char -> code in original PS3 p1 & p1_g
    ps3_ch2code = {}
    for c in ps3_p1["mbc_codes"]:
        if c not in ps3_g["mbc_glyphs"]:
            continue
        try:
            ch = bytes([(c >> 8) & 0xFF, c & 0xFF]).decode("cp932")
            ps3_ch2code[ch] = c
        except Exception:
            pass

    # Filter out any weird JP Shinjitai glyphs if needed (we'll inspect all of them visually!)
    in_ps3_orig = [ch for ch in missing if ch in ps3_ch2code]
    need_synth = [ch for ch in missing if ch not in ps3_ch2code]

    print(f"=== 1. PS3 81 MISSING CHARS SPLIT ===")
    print(f"Already in original PS3 p1/p1_g (authentic hand-drawn!): {len(in_ps3_orig)} -> {''.join(in_ps3_orig)}")
    print(f"Truly missing (need Nano Banana hand-drawn synth): {len(need_synth)} -> {''.join(need_synth)}")

    # Render visual check sheet of in_ps3_orig (p1 top, p1_g bottom) so we inspect every single one!
    cols = 10
    rows_n = (len(in_ps3_orig) + cols - 1) // cols
    chk = Image.new("RGB", (cols * 60, max(1, rows_n) * 116), (20, 20, 20))
    dr = ImageDraw.Draw(chk)
    f_lbl = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 14)
    for i, ch in enumerate(in_ps3_orig):
        c = ps3_ch2code[ch]
        g1, _ = decode_glyph(ps3_p1["data"], ps3_p1["mbc_glyphs"][c])
        g2, _ = decode_glyph(ps3_g["data"], ps3_g["mbc_glyphs"][c])
        x = (i % cols) * 60 + 6
        y = (i // cols) * 116 + 18
        dr.text((x + 14, y - 16), ch, fill=(255, 220, 120), font=f_lbl)
        chk.paste(Image.merge("RGB", (g1, g1, g1)), (x, y))
        chk.paste(Image.merge("RGB", (g2, g2, g2)), (x, y + 50))
    chk_path = os.path.join(OUT_HD_DIR, "ps3_orig_kanji_check.png")
    chk.save(chk_path)
    print(f"Saved visual check of {len(in_ps3_orig)} orig PS3 Kanji: {chk_path}")

    # Build style_ref_p1.png & style_ref_p1g.png from our verified hand-drawn output/font_rebuild/p1*.fnt!
    cur_p1 = parse_font(FONT_P1)
    cur_g = parse_font(FONT_P1G)
    cm = json.load(open(r"e:\Gemini\trustybell_analysis\output\font_rebuild\new_charmap.json", encoding="utf-8"))
    cur_ch2code = {v["char"]: int(k, 16) for k, v in cm["code_to_entry"].items()}
    style_chars = list("信赖铃音肖邦之梦波尔卡阿雷格托战斗魔法光暗火水土雨夜曲革命城森村风雪花剑盾星月海山林雾魂影祈愿旋律诗")[:49]
    for label, pf, out_name in [("p1", cur_p1, "style_ref_p1.png"), ("p1_g", cur_g, "style_ref_p1g.png")]:
        sheet = Image.new("RGB", (SIZE, SIZE), (0, 0, 0))
        for idx, ch in enumerate(style_chars):
            c = cur_ch2code[ch]
            g48, _ = decode_glyph(pf["data"], pf["mbc_glyphs"][c])
            up = upscale_glyph_48_to_192(g48)
            sheet.paste(Image.merge("RGB", (up, up, up)), ((idx % GRID_N) * CELL, (idx // GRID_N) * CELL))
        draw_red_grid(sheet)
        sheet.save(os.path.join(OUT_HD_DIR, out_name))

    # Build guide grid(s) for need_synth (7x7 = 49 per grid!)
    f_guide = ImageFont.truetype(r"C:\Windows\Fonts\NotoSansSC-VF.ttf", 136)
    f_guide.set_variation_by_name("Regular")
    batches = [need_synth[i:i + GRID_N * GRID_N] for i in range(0, len(need_synth), GRID_N * GRID_N)]
    guide_paths = []
    for bi, batch in enumerate(batches):
        sheet = Image.new("RGB", (SIZE, SIZE), (0, 0, 0))
        dr = ImageDraw.Draw(sheet)
        for idx, ch in enumerate(batch):
            cx = (idx % GRID_N) * CELL
            cy = (idx // GRID_N) * CELL
            bb = dr.textbbox((0, 0), ch, font=f_guide)
            bw, bh = bb[2] - bb[0], bb[3] - bb[1]
            dr.text((cx + (CELL - bw) // 2 - bb[0], cy + (CELL - bh) // 2 - bb[1]), ch, fill=(255, 255, 255), font=f_guide)
        draw_red_grid(sheet)
        gp = os.path.join(OUT_HD_DIR, f"ps3_guide_grid_{bi}.png")
        sheet.save(gp)
        guide_paths.append(gp)
        print(f"Saved guide grid {bi} ({len(batch)} chars): {gp}")

    # 2. EBOOT.elf DEEP SCAN: external item string table + pointer table + save/load & menu layouts!
    elf = open(ELF_PATH, "rb").read()
    print("\n=== 2. EBOOT.elf EXTERNAL ITEM TABLE & POINTERS ===")
    # Probe where VA of 0x47c020 (0x0048c020) is referenced in ELF!
    va_knife = 0x47c020 + 0x10000
    pat_va = struct.pack(">I", va_knife)
    refs_knife = []
    p = 0
    while True:
        i = elf.find(pat_va, p)
        if i < 0:
            break
        refs_knife.append(hex(i))
        p = i + 4
    print(f"Pointer refs to 'ハンティングナイフ' (VA {hex(va_knife)}): {refs_knife}")
    if refs_knife:
        ptab = int(refs_knife[0], 16)
        # Inspect pointer table entries around ptab!
        ptrs = []
        for k in range(0, 600):
            val = struct.unpack_from(">I", elf, ptab + 4 * k)[0]
            if 0x480000 <= val < 0x4B5000:
                foff = val - 0x10000
                z = elf.find(b"\x00", foff, foff + 128)
                if z > foff:
                    try:
                        s = elf[foff:z].decode("cp932")
                        ptrs.append((k, hex(ptab + 4 * k), hex(foff), z - foff, s))
                    except Exception:
                        break
                else:
                    break
            else:
                break
        print(f"  External item pointer table @ {hex(ptab)} (VA {hex(ptab+0x10000)}): {len(ptrs)} consecutive valid string pointers!")
        print("  First 5:", ptrs[:5])
        print("  Last 5:", ptrs[-5:])
    else:
        ptrs = []

    # Also check pointer refs to 12-char name table (0x494610 -> VA 0x4a4610)
    va_alg = 0x494610 + 0x10000
    refs_alg = [hex(m.start()) for m in re.finditer(re.escape(struct.pack(">I", va_alg)), elf)]
    print(f"Pointer refs to 'アレグレット' (VA {hex(va_alg)}): {refs_alg}")

    # 3. Search PS3 EBOOT.elf for Xbox 360 v1.0.4c menu/save/load spacing tables!
    print("\n=== 3. EBOOT.elf SAVE/LOAD & MENU SPACING TABLES (v1.0.4c EQUIVALENTS) ===")
    # (A) Save-slot combined level floats: (30,5,620,115,30,50,240,50,620,10,620,65,30,10)
    pat_lvl = struct.pack(">14f", 30, 5, 620, 115, 30, 50, 240, 50, 620, 10, 620, 65, 30, 10)
    lvl_hits = []
    p = 0
    while True:
        i = elf.find(pat_lvl, p)
        if i < 0:
            break
        lvl_hits.append(hex(i))
        p = i + 4
    print(f"Save-slot 14-float layout hits (Lv X=240 -> 216): {len(lvl_hits)} -> {lvl_hits}")

    # (B) Menu header blocks starting with (100, 347, -370, -15, 1000, 1000, -1)
    pat_hdr = struct.pack(">7i", 100, 347, -370, -15, 1000, 1000, -1)
    hdr_hits = []
    p = 0
    while True:
        i = elf.find(pat_hdr, p)
        if i < 0:
            break
        hdr_hits.append(hex(i))
        p = i + 4
    print(f"Menu header layout hits (100,347,-370,-15,1000,1000,-1): {len(hdr_hits)} -> {hdr_hits}")

    # (C) Save hints table right after lvl_hits (pairs of floats (x, 23.0 or 43.0))
    hint_ranges = []
    if lvl_hits:
        base_h = int(lvl_hits[-1], 16) + 56
        # Scan up to +0x600 for pairs of (x, 23 or 43)
        for off in range(base_h, min(len(elf) - 8, base_h + 0x500), 8):
            x, y = struct.unpack_from(">ff", elf, off)
            if y in (23.0, 43.0) and 16.0 < x < 1000.0:
                hint_ranges.append((hex(off), x, y))
        print(f"Save hints (x, 23/43) near {hex(base_h)}: {len(hint_ranges)} pairs | first={hint_ranges[:2]} last={hint_ranges[-2:]}")

    out = {
        "in_ps3_orig_kanji": [{"char": ch, "code_hex": f"0x{ps3_ch2code[ch]:04X}"} for ch in in_ps3_orig],
        "need_handdrawn_synth": need_synth,
        "synth_batches": ["".join(b) for b in batches],
        "guide_paths": guide_paths,
        "ext_item_ptr_table": {"refs_knife": refs_knife, "count": len(ptrs), "sample": ptrs[:10]},
        "refs_char_name_table": refs_alg,
        "save_lvl_14f_hits": lvl_hits,
        "menu_hdr_7i_hits": hdr_hits,
        "save_hint_pairs_count": len(hint_ranges),
    }
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f"Saved {OUT_JSON}")


if __name__ == "__main__":
    main()
