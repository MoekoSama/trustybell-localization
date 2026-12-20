"""1. Measure exact stroke thickness, ink fill ratio, aspect ratio, and upward slant of
   real JP Original / 1.39 Mod p1.fnt glyphs vs our 192 Nano Banana sliced glyphs.
2. Test an organic hand-drawn stroke-matching post-processor (distance-transform thinning +
   upward-right handwriting slant + smooth low-frequency hand-wobble + slender aspect)
   on the EXACT sentence '他愣怔地瞪大双眸，悄悄揪紧衣襟，婉转地递出了酿好的酱锣。' and save A/B/C comparison!
3. Also inspect cfdata/tnt43.e#1, cfdata/zzz01.e#1 around 3915, and cfdata/rtd41.e#1 context.
"""
import hashlib
import json
import os
import sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from decode_fonts_verified import parse_font, decode_glyph
from build_handdrawn_fonts import detect_grid_lines, encode_glyph_2bpp

JP_P1 = r"e:\Gemini\trustybell_analysis\work\jp_unpacked\p1.fnt"
MOD_P1 = r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\p1.fnt"
CUR_P1 = r"e:\Gemini\trustybell_analysis\output\font_rebuild\p1.fnt"
CHARMAP_NEW = r"e:\Gemini\trustybell_analysis\output\font_rebuild\new_charmap.json"
BATCHES_META = r"e:\Gemini\trustybell_analysis\work\handdrawn_synth\missing_192_batches.json"
SHEETS_MAP = r"e:\Gemini\trustybell_analysis\work\handdrawn_synth\generated_sheets.json"
JP_TEXT_JSON = r"e:\Gemini\trustybell_analysis\work\jp_text_all.json"
PROOFREAD_JSON = r"e:\Gemini\trustybell_translation_pack_edit\exported_human_proofread.json"


def ink_metrics(pf, codes):
    fills, ws, hs = [], [], []
    d = pf["data"]
    for c in codes:
        if c not in pf["mbc_glyphs"]:
            continue
        g, (x, y, w, h, _) = decode_glyph(d, pf["mbc_glyphs"][c])
        arr = np.asarray(g, dtype=np.float32) / 255.0
        fills.append(float(arr.sum()) / max(1, w * h))
        ws.append(w); hs.append(h)
    return {
        "n": len(fills),
        "avg_w": round(float(np.mean(ws)), 2),
        "avg_h": round(float(np.mean(hs)), 2),
        "avg_w_over_h": round(float(np.mean(np.array(ws) / np.maximum(1, np.array(hs)))), 3),
        "avg_ink_density_in_bbox": round(float(np.mean(fills)), 4),
    }


def erode_gray(arr: np.ndarray, radius: int = 1) -> np.ndarray:
    """Fast pure-NumPy circular grayscale erosion (thins strokes cleanly without breaking thin bridges)."""
    if radius <= 0:
        return arr
    h, w = arr.shape
    padded = np.pad(arr, radius, mode="constant", constant_values=0)
    out = padded[radius:radius + h, radius:radius + w].copy()
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            if dx * dx + dy * dy <= radius * radius + 0.5:
                out = np.minimum(out, padded[radius + dy:radius + dy + h, radius + dx:radius + dx + w])
    return out


def organic_handdrawn_warp(cell_u8: np.ndarray, ch: str,
                           thin_radius: int = 2,
                           slant_up: float = 0.055,
                           wobble_amp: float = 3.2,
                           target_w: int = 39,
                           target_h: int = 44) -> bytes:
    """Transform high-res (~180x180) clean Nano Banana glyph into authentic JP p1.fnt hand-drawn feel:
    1. Gentle grayscale thinning (matches JP p1.fnt's livelier ~3px stroke weight at 48x48).
    2. Subtle upward-right handwriting tilt (signature of JP p1.fnt horizontals).
    3. Smooth low-frequency 2D organic pen-wobble displacement field (removes ruler-straight stiffness).
    4. Slender tall optical aspect ratio (avg w~39, h~43-44 matching JP/1.39 Mod p1.fnt).
    """
    # 1. Crop ink region with generous padding
    ys, xs = np.nonzero(cell_u8 >= 40)
    bx0, bx1 = max(0, int(xs.min()) - 8), min(cell_u8.shape[1], int(xs.max()) + 9)
    by0, by1 = max(0, int(ys.min()) - 8), min(cell_u8.shape[0], int(ys.max()) + 9)
    sub = cell_u8[by0:by1, bx0:bx1].astype(np.float32)

    # Normalize working size to 192x192 so thin_radius & wobble_amp are scale-invariant!
    im_sub = Image.fromarray(sub.astype(np.uint8), mode="L")
    sw, sh = im_sub.size
    sc = 156.0 / max(sw, sh)
    nw0, nh0 = max(16, int(round(sw * sc))), max(16, int(round(sh * sc)))
    work = Image.new("L", (192, 192), 0)
    work.paste(im_sub.resize((nw0, nh0), Image.Resampling.LANCZOS), ((192 - nw0) // 2, (192 - nh0) // 2))
    arr = np.asarray(work, dtype=np.float32)

    # 2. Gentle stroke thinning: blend full erosion with partial erosion so thin strokes never break!
    if thin_radius > 0:
        er1 = erode_gray(arr, thin_radius)
        # Keep a floor of 0.35*erode(r-1) so ultra-thin strokes stay connected
        er_soft = erode_gray(arr, max(1, thin_radius - 1))
        arr = np.maximum(er1, er_soft * 0.55)

    # 3. Deterministic per-character smooth 2D organic handwriting warp (bilinear resample)
    seed = int(hashlib.md5(ch.encode("utf-8")).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed)
    H, W = arr.shape
    yy, xx = np.meshgrid(np.arange(H, dtype=np.float32), np.arange(W, dtype=np.float32), indexing="ij")
    cx, cy = W * 0.5, H * 0.5

    # Upward-right handwriting slant + slight italic lean
    shear_y = slant_up * (xx - cx)
    lean_x = -0.025 * (yy - cy)

    # 2-octave smooth sinusoidal pen wobble (wavelength 75..130 px -> gentle organic curve, zero jag!)
    p1, p2, p3, p4 = rng.uniform(0, 2 * np.pi, size=4)
    f1, f2 = rng.uniform(0.038, 0.058, size=2)
    f3, f4 = rng.uniform(0.065, 0.095, size=2)
    dx = wobble_amp * (0.7 * np.sin(yy * f1 + p1) + 0.3 * np.cos(xx * f3 + yy * 0.03 + p2)) + lean_x
    dy = wobble_amp * (0.7 * np.sin(xx * f2 + p3) + 0.3 * np.cos(yy * f4 + xx * 0.03 + p4)) + shear_y

    src_x = np.clip(xx + dx, 0, W - 1.001)
    src_y = np.clip(yy + dy, 0, H - 1.001)
    x0 = np.floor(src_x).astype(np.int32)
    y0 = np.floor(src_y).astype(np.int32)
    fx = src_x - x0
    fy = src_y - y0
    warped = (
        arr[y0, x0] * (1 - fx) * (1 - fy)
        + arr[y0, x0 + 1] * fx * (1 - fy)
        + arr[y0 + 1, x0] * (1 - fx) * fy
        + arr[y0 + 1, x0 + 1] * fx * fy
    )
    warped_u8 = np.clip(warped, 0, 255).astype(np.uint8)

    # 4. Tight crop + slender tall placement inside 48x48 matching JP p1.fnt
    ys2, xs2 = np.nonzero(warped_u8 >= 44)
    if len(xs2) == 0:
        return None
    crop = Image.fromarray(warped_u8[int(ys2.min()):int(ys2.max()) + 1, int(xs2.min()):int(xs2.max()) + 1], mode="L")
    cw, ch_px = crop.size
    # Gently slenderize width by 0.92x (matching JP p1.fnt tall slender feel!) while preserving readable min width
    desired_w = min(target_w, max(12, int(round(cw * (target_h / max(1, ch_px)) * 0.92))))
    desired_h = min(target_h, max(12, int(round(ch_px * (target_w / max(1, cw))))))
    # Choose non-distorting fit: scale height to target_h, width to 0.93 * proportional capped at target_w
    scale_h = target_h / max(1, ch_px)
    nw = min(target_w, max(12, int(round(cw * scale_h * 0.92))))
    nh = min(target_h, max(12, int(round(ch_px * (nw / max(1, cw)) / 0.92))))
    resized = crop.resize((nw, nh), Image.Resampling.LANCZOS)

    canvas = Image.new("L", (48, 48), 0)
    canvas.paste(resized, ((48 - nw) // 2, (48 - nh) // 2))
    return encode_glyph_2bpp(canvas, t1=52, t2=120, t3=185)


def main():
    jp_p1 = parse_font(JP_P1)
    cur_p1 = parse_font(CUR_P1)
    cm = json.load(open(CHARMAP_NEW, encoding="utf-8"))
    ch2code = {e["char"]: int(h, 16) for h, e in cm["code_to_entry"].items() if e["char"]}
    meta = json.load(open(BATCHES_META, encoding="utf-8"))
    missing_set = set("".join(meta["batches"]))

    mod_codes = [c for ch, c in ch2code.items() if 0x4E00 <= ord(ch) <= 0x9FFF and ch not in missing_set][:400]
    nb_codes = [ch2code[ch] for ch in missing_set]
    jp_kanji = [c for c in jp_p1["mbc_codes"] if c >= 0x889F][:400]

    print("=== INK METRICS COMPARISON (p1.fnt) ===")
    print("  JP Original Kanji   :", ink_metrics(jp_p1, jp_kanji))
    print("  1.39 Mod Hand-Drawn :", ink_metrics(cur_p1, mod_codes))
    print("  Current 192 Raw NB  :", ink_metrics(cur_p1, nb_codes))

    # Extract raw cells for test sentence characters in missing_set
    sheets = json.load(open(SHEETS_MAP, encoding="utf-8"))
    raw_cells = {}
    for bi, batch_chars in enumerate(meta["batches"]):
        rgb = np.asarray(Image.open(sheets["p1"][bi]).convert("RGB"), dtype=np.uint8)
        xcuts, ycuts = detect_grid_lines(rgb, 7)
        ink_full = np.minimum(rgb[:, :, 1], rgb[:, :, 2])
        for idx, ch in enumerate(batch_chars):
            r, c = divmod(idx, 7)
            x0, x1 = xcuts[c], xcuts[c + 1]
            y0, y1 = ycuts[r], ycuts[r + 1]
            mx, my = max(3, int((x1 - x0) * 0.03)), max(3, int((y1 - y0) * 0.03))
            cell = ink_full[y0 + my:y1 - my, x0 + mx:x1 - mx]
            cell_clean = np.where(cell < 28, 0, cell).astype(np.float32)
            pmax = float(cell_clean.max())
            raw_cells[ch] = np.clip((cell_clean / max(200.0, pmax)) * 255.0, 0, 255).astype(np.uint8)

    # Render A/B/C comparison on the EXACT sentence the user inspected!
    sent1 = "他愣怔地瞪大双眸，悄悄揪紧衣襟，婉转地递出了酿好的酱锣。"
    sent2 = "巍然崭新之巅，冽风飕飙、霞光熠熠，绚丽缥缈如天籁回响！"
    configs = [
        ("A. Current (raw Nano Banana 192 — user noticed stiffness)", None),
        ("B. Organic v1 (thin=2, slant=0.055, wobble=3.0, 39x44)", dict(thin_radius=2, slant_up=0.055, wobble_amp=3.0, target_w=39, target_h=44)),
        ("C. Organic v2 (thin=3, slant=0.070, wobble=4.2, 38x44)", dict(thin_radius=3, slant_up=0.070, wobble_amp=4.2, target_w=38, target_h=44)),
        ("D. Organic v3 (thin=2, slant=0.065, wobble=3.8, 38x44)", dict(thin_radius=2, slant_up=0.065, wobble_amp=3.8, target_w=38, target_h=44)),
    ]
    lbl = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 16)
    W = 29 * 48 + 32
    H = len(configs) * 136 + 24
    canvas = Image.new("RGB", (W, H), (16, 18, 28))
    dr = ImageDraw.Draw(canvas)
    for ci, (title, cfg) in enumerate(configs):
        yt = 12 + ci * 136
        dr.text((16, yt), title, fill=(255, 220, 120), font=lbl)
        for si, sent in enumerate([sent1, sent2]):
            cy = yt + 24 + si * 54
            for i, ch in enumerate(sent):
                cx = 16 + i * 48
                if cfg is not None and ch in raw_cells:
                    rec = organic_handdrawn_warp(raw_cells[ch], ch, **cfg)
                    g, _ = decode_glyph(rec, 0)
                else:
                    g, _ = decode_glyph(cur_p1["data"], cur_p1["mbc_glyphs"][ch2code[ch]])
                # Slight gold tint box ONLY in row A? No, keep pure white so eye judges true blend!
                fg = Image.new("RGB", (48, 48), (245, 248, 255))
                canvas.paste(fg, (cx, cy), g)
    out_ab = r"e:\Gemini\trustybell_analysis\work\handdrawn_synth\ab_organic_p1_test.png"
    canvas.save(out_ab)
    print(f"Saved A/B/C/D comparison: {out_ab}")

    # 3. Inspect cfdata/rtd41.e#1 & cfdata/zzz01.e#1 around 3915
    jp_recs = json.load(open(JP_TEXT_JSON, encoding="utf-8"))["records"]
    jp_map = {(r["file"].lower().replace("\\", "/"), int(r["blob"]), int(r["id"])): r for r in jp_recs}
    pr_map = {}
    for it in json.load(open(PROOFREAD_JSON, encoding="utf-8"))["entries"]:
        fpart, rest = it["stable_id"].split("#text:", 1)
        bpart, _lang, idpart = rest.split("/", 2)
        pr_map[(fpart.lower().replace("\\", "/"), int(bpart), int(idpart))] = it["new_proofread"]

    print("\n=== cfdata/rtd41.e#1 context (ids 0..10) ===")
    for sid in range(11):
        k = ("cfdata/rtd41.e", 1, sid)
        if k in jp_map:
            print(f"  id={sid:2d} | JP={jp_map[k]['jp_text']!r} | NEW={pr_map.get(k, '(UNFILLED)')!r}")

    print("\n=== cfdata/zzz01.e#1 around id 3915 (ids 3908..3922) ===")
    for sid in range(3908, 3923):
        k = ("cfdata/zzz01.e", 1, sid)
        if k in jp_map:
            print(f"  id={sid:4d} | JP={jp_map[k]['jp_text']!r} | NEW={pr_map.get(k, '(UNFILLED)')!r}")


if __name__ == "__main__":
    main()
