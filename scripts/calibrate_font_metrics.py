"""Measure exact BC (0x21..0x7E) and MBC glyph box metrics (x, y, w, h, x+w, y+h) from
original JP p1.fnt / p1_g.fnt and 1.39 mod p1.fnt / p1_g.fnt, and render a visual
calibration sheet comparing LXGWWenKai Regular vs Medium and NotoSansSC Medium vs Bold.
"""
import os
import sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from decode_fonts_verified import parse_font, decode_glyph

JP_P1 = r"e:\Gemini\trustybell_analysis\work\jp_unpacked\p1.fnt"
JP_G = r"e:\Gemini\trustybell_analysis\work\jp_unpacked\p1_g.fnt"
MOD_P1 = r"d:\1.39更新包\mods\trustybell_zhcn\assets\p1.fnt"
MOD_G = r"d:\1.39更新包\mods\trustybell_zhcn\assets\p1_g.fnt"

WENKAI_REG = r"e:\Gemini\trustybell_analysis\work\fonts_src\LXGWWenKai-Regular.ttf"
WENKAI_MED = r"e:\Gemini\trustybell_analysis\work\fonts_src\LXGWWenKai-Medium.ttf"
NOTO_VF = r"C:\Windows\Fonts\NotoSansSC-VF.ttf"
MSYH_BD = r"C:\Windows\Fonts\msyhbd.ttc"
OUT_CAL = r"e:\Gemini\trustybell_analysis\work\new_font_audit\font_calibration_sheet.png"


def glyph_stats(pf, code_subset, is_bc=True):
    d = pf["data"]
    gmap = pf["bc_glyphs"] if is_bc else pf["mbc_glyphs"]
    xs, ys, ws, hs, x2s, y2s = [], [], [], [], [], []
    per_char = {}
    for c in code_subset:
        if c not in gmap:
            continue
        o = gmap[c]
        x, y, w, h = d[o], d[o + 1], d[o + 2], d[o + 3]
        xs.append(x); ys.append(y); ws.append(w); hs.append(h)
        x2s.append(x + w); y2s.append(y + h)
        if is_bc and 0x21 <= c <= 0x7E:
            per_char[chr(c)] = (x, y, w, h)
    return {
        "n": len(xs),
        "avg_x": round(float(np.mean(xs)), 2) if xs else 0,
        "avg_y": round(float(np.mean(ys)), 2) if ys else 0,
        "avg_w": round(float(np.mean(ws)), 2) if ws else 0,
        "avg_h": round(float(np.mean(hs)), 2) if hs else 0,
        "avg_x2": round(float(np.mean(x2s)), 2) if x2s else 0,
        "avg_y2": round(float(np.mean(y2s)), 2) if y2s else 0,
        "max_x2": max(x2s) if x2s else 0,
        "max_y2": max(y2s) if y2s else 0,
        "sample": {k: per_char[k] for k in ["A", "H", "M", "W", "a", "g", "p", "y", "0", "8", "!", "?", ".", ",", ":", "(", ")"] if k in per_char},
    }


def quantize_2bpp_img(img_l: Image.Image) -> Image.Image:
    arr = np.asarray(img_l, dtype=np.uint8)
    out = np.zeros_like(arr)
    out[(arr >= 48) & (arr < 112)] = 85
    out[(arr >= 112) & (arr < 180)] = 170
    out[arr >= 180] = 255
    return Image.fromarray(out, mode="L")


def render_mbc_sample(ch, font):
    im = Image.new("L", (48, 48), 0)
    dr = ImageDraw.Draw(im)
    bb = dr.textbbox((0, 0), ch, font=font)
    bw, bh = bb[2] - bb[0], bb[3] - bb[1]
    dr.text(((48 - bw) // 2 - bb[0], (48 - bh) // 2 - bb[1]), ch, fill=255, font=font)
    return quantize_2bpp_img(im)


def main():
    jp_p1 = parse_font(JP_P1)
    jp_g = parse_font(JP_G)
    mod_p1 = parse_font(MOD_P1)
    mod_g = parse_font(MOD_G)

    for lbl, pf in [("jp_p1", jp_p1), ("jp_p1_g", jp_g), ("mod_p1", mod_p1), ("mod_p1_g", mod_g)]:
        s_upper = glyph_stats(pf, range(0x41, 0x5B), is_bc=True)
        s_lower = glyph_stats(pf, range(0x61, 0x7B), is_bc=True)
        s_digit = glyph_stats(pf, range(0x30, 0x3A), is_bc=True)
        s_punct = glyph_stats(pf, [0x21, 0x2C, 0x2E, 0x3A, 0x3B, 0x3F, 0x28, 0x29], is_bc=True)
        s_mbc_kanji = glyph_stats(pf, [c for c in pf["mbc_codes"] if c >= 0x889F][:500], is_bc=False)
        print(f"\n[{lbl}]")
        print(f"  BC A-Z : avg=(x={s_upper['avg_x']}, y={s_upper['avg_y']}, w={s_upper['avg_w']}, h={s_upper['avg_h']}, x2={s_upper['avg_x2']}, y2={s_upper['avg_y2']}) max_x2={s_upper['max_x2']}")
        print(f"  BC a-z : avg=(x={s_lower['avg_x']}, y={s_lower['avg_y']}, w={s_lower['avg_w']}, h={s_lower['avg_h']}, x2={s_lower['avg_x2']}, y2={s_lower['avg_y2']}) max_x2={s_lower['max_x2']}")
        print(f"  BC 0-9 : avg=(x={s_digit['avg_x']}, y={s_digit['avg_y']}, w={s_digit['avg_w']}, h={s_digit['avg_h']}, x2={s_digit['avg_x2']}, y2={s_digit['avg_y2']}) max_x2={s_digit['max_x2']}")
        print(f"  BC samples: {s_upper['sample']} | {s_lower['sample']} | {s_punct['sample']}")
        print(f"  MBC Kanji: avg=(x={s_mbc_kanji['avg_x']}, y={s_mbc_kanji['avg_y']}, w={s_mbc_kanji['avg_w']}, h={s_mbc_kanji['avg_h']}, y2={s_mbc_kanji['avg_y2']})")

    # Also check BC pixel metrics for JP p1 punct/space
    print("\nJP p1 BC 0x20 (space) present?", 0x20 in jp_p1["bc_glyphs"], "0x8140 (ideographic space) in MBC?", 0x8140 in jp_p1["mbc_glyphs"])
    if 0x8140 in jp_p1["mbc_glyphs"]:
        o = jp_p1["mbc_glyphs"][0x8140]
        print("  JP p1 0x8140 raw header (x,y,w,h):", list(jp_p1["data"][o:o+6]))
    if 0x20 in jp_p1["bc_glyphs"]:
        o = jp_p1["bc_glyphs"][0x20]
        print("  JP p1 0x20 raw header (x,y,w,h):", list(jp_p1["data"][o:o+6]))

    # Render visual calibration comparison sheet (Hanzi + punct + ASCII)
    chars = list("信赖铃音肖邦之梦战斗魔法，。！？「」—…")
    f_wk_reg = ImageFont.truetype(WENKAI_REG, 42)
    f_wk_med = ImageFont.truetype(WENKAI_MED, 42)
    f_wk_med44 = ImageFont.truetype(WENKAI_MED, 44)
    f_noto_med = ImageFont.truetype(NOTO_VF, 40)
    f_noto_med.set_variation_by_name("Medium")
    f_noto_bold = ImageFont.truetype(NOTO_VF, 40)
    f_noto_bold.set_variation_by_name("Bold")
    f_msyh_bd = ImageFont.truetype(MSYH_BD, 40)
    lbl_fnt = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 16)

    import json
    cm = json.load(open(r"e:\Gemini\trustybell_analysis\work\charmap\charmap_final.json", encoding="utf-8"))
    ch2mod = {v: int(k, 16) for k, v in cm.items()}

    rows = [
        ("1.39 Mod p1.fnt (reference target)", "mod_p1", None),
        ("LXGW WenKai Regular 42px", "ttf", f_wk_reg),
        ("LXGW WenKai Medium 42px", "ttf", f_wk_med),
        ("LXGW WenKai Medium 44px", "ttf", f_wk_med44),
        ("1.39 Mod p1_g.fnt (reference target)", "mod_g", None),
        ("NotoSansSC Medium 40px", "ttf", f_noto_med),
        ("NotoSansSC Bold 40px", "ttf", f_noto_bold),
        ("Microsoft YaHei Bold 40px", "ttf", f_msyh_bd),
    ]
    W = len(chars) * 48 + 20
    H = len(rows) * 76 + 20
    sheet = Image.new("RGB", (W, H), (22, 24, 30))
    dr = ImageDraw.Draw(sheet)
    for r_idx, (title, kind, fnt) in enumerate(rows):
        y0 = 10 + r_idx * 76
        dr.text((10, y0), title, fill=(255, 220, 120), font=lbl_fnt)
        for c_idx, ch in enumerate(chars):
            x0 = 10 + c_idx * 48
            if kind in ("mod_p1", "mod_g"):
                pf = mod_p1 if kind == "mod_p1" else mod_g
                code = ch2mod.get(ch)
                if code is None:
                    try:
                        b = ch.encode("cp932")
                        code = (b[0] << 8) | b[1]
                    except Exception:
                        code = None
                if code and code in pf["mbc_glyphs"]:
                    g, _ = decode_glyph(pf["data"], pf["mbc_glyphs"][code])
                    sheet.paste(g.convert("RGB"), (x0, y0 + 22))
            else:
                g = render_mbc_sample(ch, fnt)
                sheet.paste(g.convert("RGB"), (x0, y0 + 22))
    sheet.save(OUT_CAL)
    print(f"\nSaved calibration sheet: {OUT_CAL}")


if __name__ == "__main__":
    main()
