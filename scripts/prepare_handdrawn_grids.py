"""Prepare high-resolution 1:1 square (7x7 = 49 cells, 1344x1344 px, 192x192/cell) images for
Nano Banana hand-drawn glyph synthesis of the 192 missing Hanzi:
- style_ref_p1.png  : 49 real extracted JP Original + 1.39 Mod hand-drawn p1.fnt glyphs (white on black, #660000 red grid)
- style_ref_p1g.png : 49 real extracted JP Original + 1.39 Mod hand-drawn p1_g.fnt glyphs (white on black, #660000 red grid)
- guide_grid_0..3.png : 4 grids covering all 192 missing Hanzi (49 + 49 + 49 + 45) with clean SimSun/Noto structural reference
- jp_only_87_check.png : visual check of the 87 Hanzi taken from JP Original p1.fnt (not in 1.39 Mod)
"""
import json
import os
import re
import sys
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from decode_fonts_verified import parse_font, decode_glyph

JP_P1 = r"e:\Gemini\trustybell_analysis\work\jp_unpacked\p1.fnt"
JP_G = r"e:\Gemini\trustybell_analysis\work\jp_unpacked\p1_g.fnt"
MODPS3_P1 = r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\p1.fnt"
MODPS3_G = r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\p1_g.fnt"
CHARMAP_139 = r"e:\Gemini\trustybell_analysis\work\charmap\charmap_final.json"
PROOFREAD_JSON = r"e:\Gemini\trustybell_translation_pack_edit\exported_human_proofread.json"

OUT_DIR = r"e:\Gemini\trustybell_analysis\work\handdrawn_synth"
TAG_RE = re.compile(r"<[^>]*>|\\n")
GRID_N = 7
CELL = 192
SIZE = GRID_N * CELL  # 1344x1344


def upscale_glyph_48_to_192(g48: Image.Image) -> Image.Image:
    # Smooth bicubic upscale to 168x168 centered in 192x192 (12px margin inside cell, matching 48x48 margins)
    up = g48.resize((168, 168), Image.Resampling.BICUBIC)
    canvas = Image.new("L", (CELL, CELL), 0)
    canvas.paste(up, (12, 12))
    return canvas


def draw_red_grid(img_rgb: Image.Image):
    dr = ImageDraw.Draw(img_rgb)
    col = (110, 0, 0)
    for i in range(GRID_N + 1):
        p = min(SIZE - 1, i * CELL)
        dr.line([(p, 0), (p, SIZE - 1)], fill=col, width=2)
        dr.line([(0, p), (SIZE - 1, p)], fill=col, width=2)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    jp_p1 = parse_font(JP_P1)
    jp_g = parse_font(JP_G)
    mod_p1 = parse_font(MODPS3_P1)
    mod_g = parse_font(MODPS3_G)
    cm139 = json.load(open(CHARMAP_139, encoding="utf-8"))
    ch2mod = {v: int(k, 16) for k, v in cm139.items()}

    # Collect exact unique Hanzi from updated proofread JSON
    pr_entries = json.load(open(PROOFREAD_JSON, encoding="utf-8"))["entries"]
    new_hanzi = set()
    for it in pr_entries:
        for ch in TAG_RE.sub("", it["new_proofread"]):
            if 0x4E00 <= ord(ch) <= 0x9FFF:
                new_hanzi.add(ch)

    jp_ch2code = {}
    for c in jp_p1["mbc_codes"]:
        try:
            ch = bytes([(c >> 8) & 0xFF, c & 0xFF]).decode("cp932")
            jp_ch2code[ch] = c
        except Exception:
            pass

    missing = sorted(ch for ch in new_hanzi if ch not in ch2mod and ch not in jp_ch2code)
    jp_only = sorted(ch for ch in new_hanzi if ch not in ch2mod and ch in jp_ch2code)
    print(f"Unique new Hanzi={len(new_hanzi)}, in_mod={len(new_hanzi & set(ch2mod))}, jp_only={len(jp_only)}, missing={len(missing)}")

    # Save missing list metadata
    batches = []
    for bi in range(0, len(missing), GRID_N * GRID_N):
        batches.append(missing[bi:bi + GRID_N * GRID_N])
    meta = {"grid_n": GRID_N, "cell_px": CELL, "canvas_px": SIZE, "missing_total": len(missing), "batches": ["".join(b) for b in batches], "jp_only_87": "".join(jp_only)}
    with open(os.path.join(OUT_DIR, "missing_192_batches.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    # 1. Build Style Reference Sheets (49 diverse real hand-drawn Chinese glyphs from 1.39 Mod p1 & p1_g!)
    style_chars = list("信赖铃音肖邦之梦波尔卡阿雷格托战斗魔法光暗火水土雨夜曲革命城森村风雪花剑盾星月海山林雾魂影祈愿旋律诗")[:49]
    for label, pf, out_name in [("p1", mod_p1, "style_ref_p1.png"), ("p1_g", mod_g, "style_ref_p1g.png")]:
        sheet = Image.new("RGB", (SIZE, SIZE), (0, 0, 0))
        for idx, ch in enumerate(style_chars):
            c = ch2mod.get(ch) or jp_ch2code[ch]
            g48, _ = decode_glyph(pf["data"], pf["mbc_glyphs"][c])
            up = upscale_glyph_48_to_192(g48)
            rgb = Image.merge("RGB", (up, up, up))
            sheet.paste(rgb, ((idx % GRID_N) * CELL, (idx // GRID_N) * CELL))
        draw_red_grid(sheet)
        p = os.path.join(OUT_DIR, out_name)
        sheet.save(p)
        print(f"Saved {p}")

    # 2. Build 4 Target Structure Guide Grids (clean neutral NotoSansSC Regular in white on black, #660000 red grid)
    f_guide = ImageFont.truetype(r"C:\Windows\Fonts\NotoSansSC-VF.ttf", 136)
    f_guide.set_variation_by_name("Regular")
    for bi, batch in enumerate(batches):
        sheet = Image.new("RGB", (SIZE, SIZE), (0, 0, 0))
        dr = ImageDraw.Draw(sheet)
        for idx, ch in enumerate(batch):
            cx = (idx % GRID_N) * CELL
            cy = (idx // GRID_N) * CELL
            bb = dr.textbbox((0, 0), ch, font=f_guide)
            bw, bh = bb[2] - bb[0], bb[3] - bb[1]
            tx = cx + (CELL - bw) // 2 - bb[0]
            ty = cy + (CELL - bh) // 2 - bb[1]
            dr.text((tx, ty), ch, fill=(255, 255, 255), font=f_guide)
        draw_red_grid(sheet)
        p = os.path.join(OUT_DIR, f"guide_grid_{bi}.png")
        sheet.save(p)
        print(f"Saved {p} ({len(batch)} chars: {''.join(batch[:10])}...)")

    # 3. Also render jp_only_87_check.png so we visually audit all 87 JP-only Kanji for any weird Shinjitai!
    cols = 15
    rows = (len(jp_only) + cols - 1) // cols
    chk = Image.new("RGB", (cols * 48 + 16, rows * 48 * 2 + 64), (18, 20, 26))
    dr = ImageDraw.Draw(chk)
    lbl = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 16)
    for s_idx, (title, pf) in enumerate([("JP Original p1.fnt (87 Hanzi not in 1.39 Mod)", jp_p1), ("JP Original p1_g.fnt (87 Hanzi)", jp_g)]):
        yt = 8 + s_idx * (rows * 48 + 28)
        dr.text((8, yt), title, fill=(255, 220, 120), font=lbl)
        for i, ch in enumerate(jp_only):
            g, _ = decode_glyph(pf["data"], pf["mbc_glyphs"][jp_ch2code[ch]])
            chk.paste(g.convert("RGB"), (8 + (i % cols) * 48, yt + 22 + (i // cols) * 48))
    p_chk = os.path.join(OUT_DIR, "jp_only_87_check.png")
    chk.save(p_chk)
    print(f"Saved {p_chk}")


if __name__ == "__main__":
    main()
