import json
import os
import struct
import sys
import time
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from decode_fonts_verified import parse_font, decode_glyph

WORK = r"e:\Gemini\trustybell_analysis\work\charmap"
os.makedirs(WORK, exist_ok=True)


def get_ttf_cmap_cps(font_path, font_index=0):
    """Parse TTF/TTC cmap (format 4 & 12) without requiring fontTools."""
    raw = open(font_path, "rb").read()
    if raw[:4] == b"ttcf":
        nfonts = struct.unpack(">I", raw[8:12])[0]
        off0 = struct.unpack(">I", raw[12 + font_index * 4:16 + font_index * 4])[0]
    else:
        off0 = 0
    num_tables = struct.unpack(">H", raw[off0 + 4:off0 + 6])[0]
    cmap_off = None
    for i in range(num_tables):
        rec = off0 + 12 + i * 16
        if raw[rec:rec + 4] == b"cmap":
            cmap_off = struct.unpack(">I", raw[rec + 8:rec + 12])[0]
            break
    assert cmap_off is not None
    nsub = struct.unpack(">H", raw[cmap_off + 2:cmap_off + 4])[0]
    cps = set()
    for i in range(nsub):
        pid, eid, sub_off = struct.unpack(">HHI", raw[cmap_off + 4 + i * 8:cmap_off + 12 + i * 8])
        if not ((pid == 3 and eid in (1, 10)) or pid == 0):
            continue
        p = cmap_off + sub_off
        fmt = struct.unpack(">H", raw[p:p + 2])[0]
        if fmt == 4:
            seg2 = struct.unpack(">H", raw[p + 6:p + 8])[0]
            seg = seg2 // 2
            ends = struct.unpack(f">{seg}H", raw[p + 14:p + 14 + seg2])
            starts = struct.unpack(f">{seg}H", raw[p + 16 + seg2:p + 16 + 2 * seg2])
            for s, e in zip(starts, ends):
                if s == 0xFFFF:
                    continue
                cps.update(range(s, e + 1))
        elif fmt == 12:
            ngrp = struct.unpack(">I", raw[p + 12:p + 16])[0]
            for g in range(ngrp):
                s, e, _ = struct.unpack(">III", raw[p + 16 + g * 12:p + 28 + g * 12])
                if e <= 0xFFFF:
                    cps.update(range(s, e + 1))
    return cps


def norm_vec_dual(arr, out_sz=28):
    """Return concatenation of aspect-preserving and aspect-filled normalized 28x28 vectors."""
    ys, xs = np.where(arr > 0.15)
    if len(xs) == 0:
        return np.zeros(out_sz * out_sz, dtype=np.float32)
    sub = arr[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    # Stretch to square (cancels horizontal condensation differences between fonts!)
    pil = Image.fromarray((sub * 255).astype(np.uint8)).resize((out_sz, out_sz), Image.BILINEAR)
    v = np.asarray(pil, dtype=np.float32).ravel()
    v -= v.mean()
    n = np.linalg.norm(v)
    return v / n if n > 1e-6 else v


def build_candidates():
    noto_cps = get_ttf_cmap_cps(r"C:\Windows\Fonts\NotoSansSC-VF.ttf")
    msyh_cps = get_ttf_cmap_cps(r"C:\Windows\Fonts\msyhbd.ttc")
    usable = noto_cps | msyh_cps
    chars = set()
    # All CJK Unified Ideographs + common symbols/punctuation
    for cp in range(0x4E00, 0x9FFF + 1):
        if cp in usable:
            chars.add(chr(cp))
    for cp in list(range(0x2000, 0x2070)) + list(range(0x2100, 0x2680)) + list(range(0x3000, 0x30FF)) + list(range(0xFF00, 0xFFEF)):
        if cp in usable and cp not in (0x3000,):
            chars.add(chr(cp))
    # Also CJK Ext A common GBK chars if any
    for b1 in range(0x81, 0xFF):
        for b2 in range(0x40, 0xFF):
            if b2 == 0x7F:
                continue
            try:
                c = bytes([b1, b2]).decode("gbk")
                if len(c) == 1 and ord(c) in usable and ord(c) >= 0x21:
                    chars.add(c)
            except Exception:
                pass
    return sorted(chars, key=ord), noto_cps, msyh_cps


def main():
    t0 = time.time()
    jp_g = parse_font(r"e:\Gemini\trustybell_analysis\work\jp_unpacked\p1_g.fnt")
    m360_g = parse_font(r"d:\1.39更新包\mods\trustybell_zhcn\assets\p1_g.fnt")
    mps3_g = parse_font(r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\p1_g.fnt")
    mps3_p1 = parse_font(r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\p1.fnt")

    jp_set = set(jp_g["mbc_codes"])
    added_codes = [c for c in mps3_g["mbc_codes"] if c not in jp_set]
    print(f"Total added MBC codes in modps3_p1_g (superset of mod360): {len(added_codes)}")

    # Extract target vectors from modps3_p1_g
    t_vecs = []
    for c in added_codes:
        g, _ = decode_glyph(mps3_g["data"], mps3_g["mbc_glyphs"][c])
        t_vecs.append(norm_vec_dual(np.asarray(g, dtype=np.float32) / 255.0))
    T = np.vstack(t_vecs).astype(np.float32)  # (N, 784)
    print(f"Decoded {len(added_codes)} target glyphs in {time.time()-t0:.1f}s")

    chars, noto_cps, msyh_cps = build_candidates()
    print(f"Candidate charset size: {len(chars)}")

    # Render templates with BOTH NotoSansSC Bold and MSYH Bold, average their similarity!
    f_noto = ImageFont.truetype(r"C:\Windows\Fonts\NotoSansSC-VF.ttf", 44)
    f_noto.set_variation_by_name("Bold")
    f_msyh = ImageFont.truetype(r"C:\Windows\Fonts\msyhbd.ttc", 44)

    t1 = time.time()
    M_noto = np.zeros((len(chars), 784), dtype=np.float32)
    M_msyh = np.zeros((len(chars), 784), dtype=np.float32)
    has_noto = np.zeros(len(chars), dtype=np.bool_)
    has_msyh = np.zeros(len(chars), dtype=np.bool_)

    for idx, ch in enumerate(chars):
        cp = ord(ch)
        if cp in noto_cps:
            im = Image.new("L", (64, 64), 0)
            ImageDraw.Draw(im).text((8, 8), ch, fill=255, font=f_noto)
            M_noto[idx] = norm_vec_dual(np.asarray(im, dtype=np.float32) / 255.0)
            has_noto[idx] = True
        if cp in msyh_cps:
            im = Image.new("L", (64, 64), 0)
            ImageDraw.Draw(im).text((8, 8), ch, fill=255, font=f_msyh)
            M_msyh[idx] = norm_vec_dual(np.asarray(im, dtype=np.float32) / 255.0)
            has_msyh[idx] = True
    print(f"Rendered {len(chars)} candidate glyphs (Noto+MSYH) in {time.time()-t1:.1f}s")

    # Matrix multiply! (N, 784) @ (784, C)
    t2 = time.time()
    S_noto = T @ M_noto.T
    S_msyh = T @ M_msyh.T
    # Use max of Noto and MSYH (or weighted average where both exist)
    S = np.where(has_noto & has_msyh, 0.5 * (S_noto + S_msyh), np.where(has_noto, S_noto, S_msyh))
    print(f"Similarity matrix {S.shape} computed in {time.time()-t2:.1f}s")

    # Get top-5 for each added code
    results = []
    for i, code in enumerate(added_codes):
        row = S[i]
        top5_idx = np.argpartition(row, -5)[-5:]
        top5_idx = top5_idx[np.argsort(row[top5_idx])[::-1]]
        top5 = [(chars[j], float(row[j]), float(S_noto[i, j]), float(S_msyh[i, j])) for j in top5_idx]
        best_ch, best_sc, _, _ = top5[0]
        margin = top5[0][1] - top5[1][1]
        results.append({
            "idx": i,
            "code": code,
            "code_hex": f"0x{code:04x}",
            "char": best_ch,
            "ord": ord(best_ch),
            "score": round(best_sc, 4),
            "margin": round(margin, 4),
            "top5": [(c, round(s, 4)) for c, s, _, _ in top5],
        })

    # Monotonicity refinement: within sorted Unicode runs, if top1 breaks monotonicity
    # (ord[i-1] < ord[i+1] and not ord[i-1] < ord[i] < ord[i+1]), check top-20 for a candidate
    # strictly between ord[i-1] and ord[i+1] with high similarity!
    fixed_mono = 0
    for i in range(1, len(results) - 1):
        prev_o = results[i - 1]["ord"]
        next_o = results[i + 1]["ord"]
        cur_o = results[i]["ord"]
        if prev_o < next_o and (next_o - prev_o) < 800 and not (prev_o < cur_o < next_o):
            # Look for best char strictly in (prev_o, next_o)
            row = S[i]
            best_in_range = None
            for j, ch in enumerate(chars):
                co = ord(ch)
                if prev_o < co < next_o:
                    if best_in_range is None or row[j] > best_in_range[1]:
                        best_in_range = (ch, float(row[j]))
            if best_in_range and best_in_range[1] >= results[i]["score"] - 0.12:
                old = results[i]["char"]
                results[i]["mono_orig"] = (old, results[i]["score"])
                results[i]["char"] = best_in_range[0]
                results[i]["ord"] = ord(best_in_range[0])
                results[i]["score"] = round(best_in_range[1], 4)
                fixed_mono += 1

    # Stats
    scores = [r["score"] for r in results]
    low_conf = [r for r in results if r["score"] < 0.85 or r["margin"] < 0.02]
    # Check duplicates
    from collections import Counter
    ch_counts = Counter(r["char"] for r in results)
    dups = {ch: cnt for ch, cnt in ch_counts.items() if cnt > 1}

    print(f"\n=== RECOVERY SUMMARY ===")
    print(f"Total recovered: {len(results)}")
    print(f"Mean score: {np.mean(scores):.4f}, Median: {np.median(scores):.4f}, Min: {np.min(scores):.4f}")
    print(f"Score >= 0.90: {sum(s >= 0.90 for s in scores)}/{len(scores)}")
    print(f"Score >= 0.85: {sum(s >= 0.85 for s in scores)}/{len(scores)}")
    print(f"Monotonicity auto-fixed: {fixed_mono}")
    print(f"Low-conf (score<0.85 or margin<0.02): {len(low_conf)}")
    print(f"Duplicate mapped chars: {len(dups)} -> {list(dups.items())[:25]}")

    # Save raw recovery JSON
    out_json = os.path.join(WORK, "recovered_charmap_raw.json")
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    print(f"Saved {out_json}")

    # Build quick lookup dict (JP standard cp932 + recovered added codes) and test on options/assets.toml!
    code_to_char = {r["code"]: r["char"] for r in results}

    def decode_custom_sjis(b):
        out = []
        i = 0
        while i < len(b):
            c = b[i]
            if ((0x81 <= c <= 0x9F) or (0xE0 <= c <= 0xFC)) and i + 1 < len(b):
                code = (c << 8) | b[i + 1]
                if code in code_to_char:
                    out.append(code_to_char[code])
                else:
                    try:
                        out.append(bytes([c, b[i + 1]]).decode("cp932"))
                    except Exception:
                        out.append(f"[?{code:04x}]")
                i += 2
            else:
                out.append(chr(c))
                i += 1
        return "".join(out)

    print("\n=== TEST DECODE: trustybell_zhcn_options/assets.toml ===")
    opt_raw = open(r"d:\1.39更新包\mods\trustybell_zhcn_options\assets.toml", "rb").read()
    for ln in opt_raw.splitlines()[:35]:
        print(" ", decode_custom_sjis(ln))

    print("\n=== TEST DECODE: first 15 lines of 360 JPN.csv ===")
    csv_raw = open(r"d:\1.39更新包\mods\trustybell_zhcn\assets\text\JPN.csv", "rb").read()
    for ln in csv_raw.splitlines()[1:16]:
        print(" ", decode_custom_sjis(ln)[:120])

    # Render contact sheet of ALL low-conf + duplicate + mono-fixed glyphs for visual review!
    suspect_ids = set(r["idx"] for r in low_conf)
    for r in results:
        if r["char"] in dups or "mono_orig" in r:
            suspect_ids.add(r["idx"])
    suspects = [results[i] for i in sorted(suspect_ids)]
    print(f"\nTotal suspect glyphs for visual audit: {len(suspects)}")
    if suspects:
        cols = 10
        cell_w, cell_h = 120, 68
        rows = (len(suspects) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * cell_w, rows * cell_h), (24, 24, 24))
        draw = ImageDraw.Draw(sheet)
        lbl_font = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 14)
        for k, r in enumerate(suspects):
            gx = (k % cols) * cell_w
            gy = (k // cols) * cell_h
            # Paste p1 (left) and p1_g (right)
            g1, _ = decode_glyph(mps3_p1["data"], mps3_p1["mbc_glyphs"][r["code"]])
            g2, _ = decode_glyph(mps3_g["data"], mps3_g["mbc_glyphs"][r["code"]])
            sheet.paste(g1.convert("RGB"), (gx + 2, gy + 18))
            sheet.paste(g2.convert("RGB"), (gx + 52, gy + 18))
            draw.text((gx + 2, gy + 1), f"{r['code_hex'][2:]}:{r['char']} {r['score']:.2f}", fill=(255, 220, 80), font=lbl_font)
        spath = os.path.join(WORK, "suspect_glyphs_audit.png")
        sheet.save(spath)
        print(f"Saved suspect audit sheet: {spath} ({sheet.size})")


if __name__ == "__main__":
    main()
