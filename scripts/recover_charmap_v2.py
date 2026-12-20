import json
import os
import struct
import sys
import time
from collections import Counter
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from decode_fonts_verified import parse_font, decode_glyph

WORK = r"e:\Gemini\trustybell_analysis\work\charmap"
os.makedirs(WORK, exist_ok=True)


def get_ttf_cmap_cps(font_path, font_index=0):
    raw = open(font_path, "rb").read()
    if raw[:4] == b"ttcf":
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


def norm_vec_preserve(arr, out_sz=32):
    """Aspect-preserving centered normalization in 32x32 canvas."""
    ys, xs = np.where(arr > 0.15)
    if len(xs) == 0:
        return np.zeros(out_sz * out_sz, dtype=np.float32)
    sub = arr[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    sh, sw = sub.shape
    sc = min((out_sz - 4.0) / max(sh, 1), (out_sz - 4.0) / max(sw, 1))
    nw, nh = max(1, round(sw * sc)), max(1, round(sh * sc))
    pil = Image.fromarray((sub * 255).astype(np.uint8)).resize((nw, nh), Image.BILINEAR)
    c = np.zeros((out_sz, out_sz), dtype=np.float32)
    oy, ox = (out_sz - nh) // 2, (out_sz - nw) // 2
    c[oy:oy + nh, ox:ox + nw] = np.asarray(pil, dtype=np.float32) / 255.0
    v = c.ravel()
    v -= v.mean()
    n = np.linalg.norm(v)
    return v / n if n > 1e-6 else v


def build_gb2312_set():
    s = set()
    for b1 in range(0xA1, 0xF8):
        for b2 in range(0xA1, 0xFF):
            try:
                c = bytes([b1, b2]).decode("gb2312")
                if len(c) == 1:
                    s.add(ord(c))
            except Exception:
                pass
    return s


def build_candidates():
    noto_cps = get_ttf_cmap_cps(r"C:\Windows\Fonts\NotoSansSC-VF.ttf")
    msyh_cps = get_ttf_cmap_cps(r"C:\Windows\Fonts\msyhbd.ttc")
    usable = noto_cps | msyh_cps
    chars = []
    # Keep CJK Unified Ideographs + common punctuation (U+00B7, U+2014..U+2026, U+3001..U+3017, U+FF01..U+FF5E)
    for cp in [0x00B7, 0x2014, 0x2018, 0x2019, 0x201C, 0x201D, 0x2026, 0x25CB, 0x25CF, 0x2605, 0x2606] + list(range(0x3001, 0x3018)):
        if cp in usable:
            chars.append(chr(cp))
    for cp in range(0x4E00, 0x9FFF + 1):
        if cp in usable:
            chars.append(chr(cp))
    chars = sorted(set(chars), key=ord)
    return chars, noto_cps, msyh_cps


def viterbi_monotonic(slot_indices, S, chars, gb2312, top_k=40, min_cp=0x4E00):
    """Find strictly-increasing Unicode assignment for slot_indices maximizing total score."""
    n = len(slot_indices)
    cp_arr = np.array([ord(c) for c in chars], dtype=np.int32)
    cands = []
    for pos_i, si in enumerate(slot_indices):
        row = S[si]
        adj = row + gb2312 * 0.025
        # Only allow non-CJK punctuation on very first 2 slots of main run if min_cp==0
        if min_cp > 0 or pos_i >= 2:
            adj = np.where(cp_arr >= 0x4E00, adj, -10.0)
        idx = np.argpartition(adj, -top_k)[-top_k:]
        idx = idx[np.argsort(adj[idx])[::-1]]
        cands.append([(int(j), ord(chars[j]), float(adj[j]), float(row[j])) for j in idx])

    # DP: dp[i][k] = best total score ending at slot i with candidate k
    dp = [[-1e18] * top_k for _ in range(n)]
    back = [[-1] * top_k for _ in range(n)]
    for k in range(top_k):
        dp[0][k] = cands[0][k][2]

    for i in range(1, n):
        prev_c = cands[i - 1]
        cur_c = cands[i]
        for k in range(top_k):
            co = cur_c[k][1]
            sc = cur_c[k][2]
            best_val = -1e18
            best_p = -1
            for p in range(top_k):
                if prev_c[p][1] < co:
                    v = dp[i - 1][p] + sc
                    if v > best_val:
                        best_val = v
                        best_p = p
            if best_p >= 0:
                dp[i][k] = best_val
                back[i][k] = best_p
            else:
                # Fallback if top_k didn't cover (rare): pick best predecessor anyway with penalty
                p = int(np.argmax(dp[i - 1]))
                dp[i][k] = dp[i - 1][p] + sc - 1.0
                back[i][k] = p

    best_last = int(np.argmax(dp[n - 1]))
    chosen = [None] * n
    cur = best_last
    for i in range(n - 1, -1, -1):
        j, cp, adj_sc, raw_sc = cands[i][cur]
        # Compute margin against runner-up in top_k
        alts = [(chars[jj], round(rs, 4)) for jj, _, _, rs in cands[i][:5]]
        chosen[i] = (chars[j], cp, raw_sc, adj_sc, alts)
        cur = back[i][cur]
    return chosen


def main():
    t0 = time.time()
    jp_p1 = parse_font(r"e:\Gemini\trustybell_analysis\work\jp_unpacked\p1.fnt")
    jp_g = parse_font(r"e:\Gemini\trustybell_analysis\work\jp_unpacked\p1_g.fnt")
    mps3_p1 = parse_font(r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\p1.fnt")
    mps3_g = parse_font(r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\p1_g.fnt")

    # Use p1.fnt added codes (2,703 codes — exact superset of mod360 2,616 + modps3 extra 87)
    jp_set = set(jp_p1["mbc_codes"])
    added_codes = [c for c in mps3_p1["mbc_codes"] if c not in jp_set]
    print(f"Total added MBC codes in modps3_p1: {len(added_codes)}")
    code_to_pos = {c: i for i, c in enumerate(added_codes)}

    # Decode target vectors from modps3_p1_g (since every code in mps3_p1 is also in mps3_p1_g!)
    t_vecs = []
    for c in added_codes:
        g, _ = decode_glyph(mps3_g["data"], mps3_g["mbc_glyphs"][c])
        t_vecs.append(norm_vec_preserve(np.asarray(g, dtype=np.float32) / 255.0))
    T = np.vstack(t_vecs).astype(np.float32)

    chars, noto_cps, msyh_cps = build_candidates()
    gb2312_set = build_gb2312_set()
    gb2312_mask = np.array([1.0 if ord(c) in gb2312_set else 0.0 for c in chars], dtype=np.float32)
    print(f"Candidate charset: {len(chars)} (GB2312 in set: {int(gb2312_mask.sum())})")

    f_noto = ImageFont.truetype(r"C:\Windows\Fonts\NotoSansSC-VF.ttf", 44)
    f_noto.set_variation_by_name("Bold")
    f_msyh = ImageFont.truetype(r"C:\Windows\Fonts\msyhbd.ttc", 44)
    f_simhei = ImageFont.truetype(r"C:\Windows\Fonts\simhei.ttf", 44)
    simhei_cps = get_ttf_cmap_cps(r"C:\Windows\Fonts\simhei.ttf")

    M_noto = np.zeros((len(chars), 1024), dtype=np.float32)
    M_msyh = np.zeros((len(chars), 1024), dtype=np.float32)
    M_simh = np.zeros((len(chars), 1024), dtype=np.float32)
    has_n = np.zeros(len(chars), dtype=np.bool_)
    has_m = np.zeros(len(chars), dtype=np.bool_)
    has_s = np.zeros(len(chars), dtype=np.bool_)

    for idx, ch in enumerate(chars):
        cp = ord(ch)
        if cp in noto_cps:
            im = Image.new("L", (64, 64), 0)
            ImageDraw.Draw(im).text((8, 8), ch, fill=255, font=f_noto)
            M_noto[idx] = norm_vec_preserve(np.asarray(im, dtype=np.float32) / 255.0)
            has_n[idx] = True
        if cp in msyh_cps:
            im = Image.new("L", (64, 64), 0)
            ImageDraw.Draw(im).text((8, 8), ch, fill=255, font=f_msyh)
            M_msyh[idx] = norm_vec_preserve(np.asarray(im, dtype=np.float32) / 255.0)
            has_m[idx] = True
        if cp in simhei_cps:
            im = Image.new("L", (64, 64), 0)
            ImageDraw.Draw(im).text((8, 8), ch, fill=255, font=f_simhei)
            M_simh[idx] = norm_vec_preserve(np.asarray(im, dtype=np.float32) / 255.0)
            has_s[idx] = True
    print(f"Rendered templates in {time.time()-t0:.1f}s")

    Sn = T @ M_noto.T
    Sm = T @ M_msyh.T
    Ss = T @ M_simh.T
    # Weighted ensemble (Noto Bold + MSYH Bold + SimHei)
    w_sum = np.where(has_n, 0.45, 0.0) + np.where(has_m, 0.40, 0.0) + np.where(has_s, 0.15, 0.0)
    S = (np.where(has_n, 0.45 * Sn, 0.0) + np.where(has_m, 0.40 * Sm, 0.0) + np.where(has_s, 0.15 * Ss, 0.0)) / np.maximum(w_sum, 1e-6)

    # Define the exact ordered monotonic runs by Shift-JIS code ranges!
    # Run 1 (main 2560 chars, U+4E00..U+9F99):
    #   0x84fc..0x9ffc  -> 0x8397..0x84fb -> 0x81ad..0x82fc -> 0xf840..0xf97e
    # Wait: check 0x84fc! Earlier 0x84fc was '路' (end of 0x8397..0x84fc) and 0x84fd was '·' (middle dot U+00B7) and 0x84fe was '一' (U+4E00)!
    # Let's inspect 0x84fa..0x8504 first using raw S!
    print("\n--- Check boundary around 0x84fa..0x8505 ---")
    for c in range(0x84f8, 0x8506):
        if c in code_to_pos:
            si = code_to_pos[c]
            top3 = np.argsort(S[si])[-3:][::-1]
            print(f"  0x{c:04x}: {[(chars[j], round(float(S[si,j]),4)) for j in top3]}")

    # Build ordered run lists
    run_main_part1 = [code_to_pos[c] for c in added_codes if 0x84fd <= c <= 0x9ffc]
    run_main_part2 = [code_to_pos[c] for c in added_codes if 0x8397 <= c <= 0x84fc]
    run_main_part3 = [code_to_pos[c] for c in added_codes if 0x81ad <= c <= 0x82fc]
    run_main_part4 = [code_to_pos[c] for c in added_codes if 0xf840 <= c <= 0xf97e]
    run_main = run_main_part1 + run_main_part2 + run_main_part3 + run_main_part4

    run_e = [code_to_pos[c] for c in added_codes if 0xf980 <= c <= 0xf9b4]
    run_f = [code_to_pos[c] for c in added_codes if 0xf9b5 <= c <= 0xf9b7]
    run_g = [code_to_pos[c] for c in added_codes if 0xf9b8 <= c <= 0xfa41]
    run_h = [code_to_pos[c] for c in added_codes if 0xfa42 <= c <= 0xfa4e]
    singles = [code_to_pos[c] for c in added_codes if c in (0xe49d, 0xeaa2, 0xfbfc)]

    covered = set(run_main + run_e + run_f + run_g + run_h + singles)
    missing_from_runs = [added_codes[i] for i in range(len(added_codes)) if i not in covered]
    print(f"\nRun sizes: main={len(run_main)}, E={len(run_e)}, F={len(run_f)}, G={len(run_g)}, H={len(run_h)}, singles={len(singles)}, uncovered={[hex(x) for x in missing_from_runs]}")
    if missing_from_runs:
        singles.extend(code_to_pos[c] for c in missing_from_runs)

    # Run Viterbi on each monotonic run
    final = {}
    for rname, rlist in [("main", run_main), ("E", run_e), ("F", run_f), ("G", run_g), ("H", run_h)]:
        chosen = viterbi_monotonic(rlist, S, chars, gb2312_mask, top_k=45, min_cp=(0 if rname == "main" else 0x4E00))
        # Check monotonicity violations
        viols = 0
        for k in range(1, len(chosen)):
            if chosen[k][1] <= chosen[k - 1][1]:
                viols += 1
        print(f"  Viterbi [{rname}] n={len(rlist)} violations={viols} head={''.join(x[0] for x in chosen[:10])} tail={''.join(x[0] for x in chosen[-10:])}")
        for si, (ch, cp, raw_sc, adj_sc, alts) in zip(rlist, chosen):
            final[added_codes[si]] = {
                "code": added_codes[si],
                "code_hex": f"0x{added_codes[si]:04x}",
                "run": rname,
                "char": ch,
                "ord": cp,
                "score": round(raw_sc, 4),
                "top5": alts,
            }

    for si in singles:
        row = S[si] + gb2312_mask * 0.025
        top5 = np.argsort(row)[-5:][::-1]
        best = top5[0]
        final[added_codes[si]] = {
            "code": added_codes[si],
            "code_hex": f"0x{added_codes[si]:04x}",
            "run": "single",
            "char": chars[best],
            "ord": ord(chars[best]),
            "score": round(float(S[si, best]), 4),
            "top5": [(chars[j], round(float(S[si, j]), 4)) for j in top5],
        }

    # Audit!
    ordered = [final[c] for c in added_codes]
    scores = [r["score"] for r in ordered]
    ch_counts = Counter(r["char"] for r in ordered)
    dups = {ch: cnt for ch, cnt in ch_counts.items() if cnt > 1}
    # Flag any entry where chosen != raw top-1 OR score < 0.82 OR in dups OR single
    suspects = []
    for r in ordered:
        raw_top1 = r["top5"][0][0]
        reasons = []
        if r["char"] != raw_top1:
            reasons.append(f"dp!=top1({raw_top1})")
        if r["score"] < 0.72:
            reasons.append("low_sc")
        if r["char"] in dups:
            reasons.append("dup")
        if r["run"] in ("F", "single"):
            reasons.append(r["run"])
        if ord(r["char"]) not in gb2312_set:
            reasons.append("non_gb2312")
        if reasons:
            r["audit_reasons"] = reasons
            suspects.append(r)

    print(f"\n=== V2 MONOTONIC VITERBI SUMMARY ===")
    print(f"Total codes: {len(ordered)}")
    print(f"Mean score: {np.mean(scores):.4f}, Median: {np.median(scores):.4f}, Min: {np.min(scores):.4f}")
    print(f"Score >= 0.85: {sum(s >= 0.85 for s in scores)}/{len(scores)}")
    print(f"Score >= 0.80: {sum(s >= 0.80 for s in scores)}/{len(scores)}")
    print(f"Duplicate chars: {len(dups)} -> {list(dups.items())}")
    print(f"Flagged for visual audit: {len(suspects)}")

    # Save v2 charmap
    out_json = os.path.join(WORK, "recovered_charmap_v2.json")
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(ordered, f, ensure_ascii=False, indent=1)

    # Test decode options/assets.toml and JPN.csv!
    c2ch = {r["code"]: r["char"] for r in ordered}
    def decode_custom(b):
        out = []
        i = 0
        while i < len(b):
            c = b[i]
            if ((0x81 <= c <= 0x9F) or (0xE0 <= c <= 0xFC)) and i + 1 < len(b):
                code = (c << 8) | b[i + 1]
                if code in c2ch:
                    out.append(c2ch[code])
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

    print("\n=== V2 DECODE TEST: options/assets.toml ===")
    for ln in open(r"d:\1.39更新包\mods\trustybell_zhcn_options\assets.toml", "rb").read().splitlines():
        if b"=" in ln and not ln.startswith(b"#"):
            print(" ", decode_custom(ln))

    print("\n=== V2 DECODE TEST: 360 JPN.csv lines 1..15 ===")
    for ln in open(r"d:\1.39更新包\mods\trustybell_zhcn\assets\text\JPN.csv", "rb").read().splitlines()[1:16]:
        print(" ", decode_custom(ln)[:120])

    # Render audit contact sheets (max 80 per page so clearly readable!)
    per_page = 80
    lbl_font = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 14)
    for page in range((len(suspects) + per_page - 1) // per_page):
        chunk = suspects[page * per_page:(page + 1) * per_page]
        cols = 8
        cw, ch_px = 128, 70
        rows = (len(chunk) + cols - 1) // cols
        im = Image.new("RGB", (cols * cw, rows * ch_px), (20, 20, 20))
        dr = ImageDraw.Draw(im)
        for k, r in enumerate(chunk):
            gx, gy = (k % cols) * cw, (k // cols) * ch_px
            g1, _ = decode_glyph(mps3_p1["data"], mps3_p1["mbc_glyphs"][r["code"]])
            g2, _ = decode_glyph(mps3_g["data"], mps3_g["mbc_glyphs"][r["code"]])
            im.paste(g1.convert("RGB"), (gx + 2, gy + 20))
            im.paste(g2.convert("RGB"), (gx + 54, gy + 20))
            dr.text((gx + 2, gy + 1), f"{r['code_hex'][2:]}:{r['char']} {r['score']:.2f}", fill=(255, 220, 80), font=lbl_font)
        sp = os.path.join(WORK, f"audit_v2_p{page}.png")
        im.save(sp)
        print(f"Saved audit sheet: {sp} ({len(chunk)} glyphs)")


if __name__ == "__main__":
    main()
