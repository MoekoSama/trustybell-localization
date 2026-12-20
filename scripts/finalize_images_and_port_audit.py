"""Step 4 & 5:
1. Export full font glyph comparison sheets & font binary metrics into output/images/fonts/.
2. Run deep Xbox 360 JP porting feasibility audit:
   - default.xex 23 BTX blobs: exact original language sub-block capacity vs CN360 deduped size!
   - .e containers: count of containers needing resize/reloc fixup vs preserve-size.
   - Texture mapping: compare 360-mod & PS3-mod PNGs against JP Xbox 360 NTX2 dimensions (including AppKeep, BattleKeep, title.bmd, cfdata/e*.e).
   - FONT format round-trip serialization test + stylized font synthesis PoC!
"""
import json
import os
import struct
import sys
from collections import Counter
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
sys.path.insert(0, r"e:\Gemini\trustybell_analysis\refs")
from decode_fonts_verified import parse_font, decode_glyph
from scripts_btx import find_btx

OUT_IMG_FONTS = r"e:\Gemini\trustybell_analysis\output\images\fonts"
os.makedirs(OUT_IMG_FONTS, exist_ok=True)
OUT_ANALYSIS = r"e:\Gemini\trustybell_analysis\output\analysis"
os.makedirs(OUT_ANALYSIS, exist_ok=True)


def encode_glyph_2bpp(img_l: Image.Image) -> bytes:
    """Encode a 48x48 L-mode grayscale image into exact Trusty Bell FONT 2bpp glyph record."""
    arr = list(img_l.getdata())
    w_full, h_full = img_l.size
    # Quantize 0..255 -> 0,1,2,3 (matching pal [0x40, 0x80, 0xC0, 0x00] / 4-level alpha)
    q = [0 if p < 48 else (1 if p < 112 else (2 if p < 180 else 3)) for p in arr]
    # Find tight bounding box
    xs, ys = [], []
    for y in range(h_full):
        row = q[y * w_full:(y + 1) * w_full]
        for x, v in enumerate(row):
            if v:
                xs.append(x)
                ys.append(y)
    if not xs:
        return bytes([0, 0, 1, 1, 0])
    x0, x1 = min(xs), max(xs)
    y0, y1 = min(ys), max(ys)
    gw = x1 - x0 + 1
    gh = y1 - y0 + 1
    stride = (gw >> 2) + 1
    out = bytearray([x0, y0, gw, gh])
    for ry in range(gh):
        row_bytes = bytearray(stride)
        yy = y0 + ry
        for rx in range(gw):
            val = q[yy * w_full + (x0 + rx)]
            if val:
                row_bytes[rx >> 2] |= (val << (6 - 2 * (rx & 3)))
        out.extend(row_bytes)
    return bytes(out)


def serialize_font(cell_w, cell_h, pal, bc_section_bytes: bytes, mbc_glyph_map: dict) -> bytes:
    """Serialize a valid Trusty Bell FONT file from raw BC section + {code: glyph_bytes}."""
    codes = sorted(mbc_glyph_map.keys())
    n = len(codes)
    # TABL chunk: 'TABL' + u32 size (padded to 4) + u16be[n]
    tabl_body = struct.pack(f">{n}H", *codes)
    if len(tabl_body) % 4 != 0:
        tabl_body += b"\x00" * (4 - (len(tabl_body) % 4))
    tabl_chunk = b"TABL" + struct.pack(">I", 8 + len(tabl_body)) + tabl_body

    # DATA chunk: 'DATA' + u32 size + u32be[n] offsets (relative to DATA start) + glyph blobs
    offs_table_size = n * 4
    cur_off = 8 + offs_table_size
    offsets = []
    blobs = bytearray()
    for c in codes:
        offsets.append(cur_off)
        gb = mbc_glyph_map[c]
        blobs.extend(gb)
        cur_off += len(gb)
    # Pad DATA to 4-byte boundary
    if len(blobs) % 4 != 0:
        blobs.extend(b"\x00" * (4 - (len(blobs) % 4)))
    data_chunk = b"DATA" + struct.pack(">I", 8 + offs_table_size + len(blobs)) + struct.pack(f">{n}I", *offsets) + bytes(blobs)

    mbc_chunk = b"MBC " + struct.pack(">II", 12 + len(tabl_chunk) + len(data_chunk), n) + tabl_chunk + data_chunk
    total_size = 20 + len(bc_section_bytes) + len(mbc_chunk)
    hdr = b"FONT" + struct.pack(">IHHHH", total_size, 0x0100, 0x0200, cell_w, cell_h) + bytes(pal)
    return hdr + bc_section_bytes + mbc_chunk


def test_font_roundtrip(path, label):
    """Prove our FONT spec is 100% exact by round-trip rebuilding an existing .fnt byte-for-byte."""
    orig = open(path, "rb").read()
    pf = parse_font(path)
    bc_bytes = orig[pf["bc_off"]:pf["bc_off"] + pf["bc_size"]]
    # Extract raw glyph records for every MBC code
    glyph_map = {}
    d = pf["data"]
    for c in pf["mbc_codes"]:
        o = pf["mbc_glyphs"][c]
        w, h = d[o + 2], d[o + 3]
        sz = 4 + ((w >> 2) + 1) * h
        glyph_map[c] = d[o:o + sz]
    rebuilt = serialize_font(pf["cell_w"], pf["cell_h"], pf["pal"], bc_bytes, glyph_map)
    exact = (rebuilt == orig)
    diff_at = next((i for i in range(min(len(orig), len(rebuilt))) if orig[i] != rebuilt[i]), None)
    print(f"[FONT roundtrip {label}] orig={len(orig)} rebuilt={len(rebuilt)} BYTE_EXACT={exact} first_diff={diff_at}")
    return exact


def build_font_comparison_images():
    jp_p1 = parse_font(r"e:\Gemini\trustybell_analysis\work\jp_unpacked\p1.fnt")
    jp_g = parse_font(r"e:\Gemini\trustybell_analysis\work\jp_unpacked\p1_g.fnt")
    m360_p1 = parse_font(r"d:\1.39更新包\mods\trustybell_zhcn\assets\p1.fnt")
    m360_g = parse_font(r"d:\1.39更新包\mods\trustybell_zhcn\assets\p1_g.fnt")
    mps3_p1 = parse_font(r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\p1.fnt")
    mps3_g = parse_font(r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\p1_g.fnt")

    cm = json.load(open(r"e:\Gemini\trustybell_analysis\work\charmap\charmap_final.json", encoding="utf-8"))
    ch2code = {v: int(k, 16) for k, v in cm.items()}

    # 1. Side-by-side style showcase: JP original Kanji vs 1.39 mod Chinese (p1 & p1_g) vs Windows Kai/YaHei synthesis PoC!
    sample_sentence = "信赖铃音肖邦之梦波尔卡阿雷格雷托雨滴夜曲革命战斗魔法恢复道具装备"
    cols = 16
    rows_text = [sample_sentence[:16], sample_sentence[16:32]]
    lbl = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 16)
    f_kai = ImageFont.truetype(r"C:\Windows\Fonts\STKAITI.TTF", 42)
    f_noto = ImageFont.truetype(r"C:\Windows\Fonts\NotoSansSC-VF.ttf", 40)
    f_noto.set_variation_by_name("Bold")

    # Render 4 strips for the 16 chars:
    # Strip 1: 1.39 Mod p1.fnt (special WenKai-like pen-script)
    # Strip 2: 1.39 Mod p1_g.fnt (Gothic/Sans)
    # Strip 3: PoC synthesized 2bpp FONT from STKAITI.TTF (quantized + decoded back through decode_glyph!)
    # Strip 4: PoC synthesized 2bpp FONT from NotoSansSC Bold (quantized + decoded back through decode_glyph!)
    canvas = Image.new("RGB", (cols * 48 + 16, 4 * 82 + 24), (18, 20, 26))
    dr = ImageDraw.Draw(canvas)
    strips = [
        ("1.39 Mod p1.fnt (实提取 - 手写楷体风 / 霞鹜文楷风格, 48x48 2bpp)", "mod_p1"),
        ("1.39 Mod p1_g.fnt (实提取 - 黑体UI风, 48x48 2bpp)", "mod_p1g"),
        ("PoC 仿制生成 p1.fnt (华文楷体 STKAITI -> 2bpp 编码再解码验证)", "poc_kai"),
        ("PoC 仿制生成 p1_g.fnt (NotoSansSC Bold -> 2bpp 编码再解码验证)", "poc_noto"),
    ]
    chars16 = list(sample_sentence[:16])
    for s_idx, (title, kind) in enumerate(strips):
        y_top = 12 + s_idx * 82
        dr.text((8, y_top), title, fill=(255, 225, 120), font=lbl)
        for i, ch in enumerate(chars16):
            x_left = 8 + i * 48
            if kind == "mod_p1":
                code = ch2code[ch]
                g, _ = decode_glyph(m360_p1["data"], m360_p1["mbc_glyphs"][code])
            elif kind == "mod_p1g":
                code = ch2code[ch]
                g, _ = decode_glyph(m360_g["data"], m360_g["mbc_glyphs"][code])
            else:
                fnt = f_kai if kind == "poc_kai" else f_noto
                im = Image.new("L", (48, 48), 0)
                d2 = ImageDraw.Draw(im)
                bb = d2.textbbox((0, 0), ch, font=fnt)
                bw, bh = bb[2] - bb[0], bb[3] - bb[1]
                d2.text(((48 - bw) // 2 - bb[0], (48 - bh) // 2 - bb[1]), ch, fill=255, font=fnt)
                rec = encode_glyph_2bpp(im)
                g, _ = decode_glyph(rec, 0)
            canvas.paste(g.convert("RGB"), (x_left, y_top + 24))
    out_comp = os.path.join(OUT_IMG_FONTS, "font_style_comparison_and_poc.png")
    canvas.save(out_comp)
    print(f"Saved {out_comp}")

    # 2. Export full JP original p1.fnt & p1_g.fnt sample pages and full 2,703 added Chinese glyph sheets!
    def save_full_sheet(pf, codes, path, cols=32):
        rows = (len(codes) + cols - 1) // cols
        im = Image.new("L", (cols * 48, rows * 48), 16)
        for idx, c in enumerate(codes):
            g, _ = decode_glyph(pf["data"], pf["mbc_glyphs"][c])
            im.paste(g, ((idx % cols) * 48, (idx // cols) * 48))
        im.save(path)
        print(f"Saved {path} ({im.size}, {len(codes)} glyphs)")

    jp_set = set(jp_p1["mbc_codes"])
    added_360 = [c for c in m360_p1["mbc_codes"] if c not in jp_set]
    added_ps3_all = [c for c in mps3_p1["mbc_codes"] if c not in jp_set]

    save_full_sheet(jp_p1, jp_p1["mbc_codes"][:512], os.path.join(OUT_IMG_FONTS, "jp_orig_p1_first512.png"), cols=32)
    save_full_sheet(jp_g, jp_g["mbc_codes"][:512], os.path.join(OUT_IMG_FONTS, "jp_orig_p1g_first512.png"), cols=32)
    save_full_sheet(m360_p1, added_360[:512], os.path.join(OUT_IMG_FONTS, "mod360_zhcn_p1_added_sample512.png"), cols=32)
    save_full_sheet(m360_g, added_360[:512], os.path.join(OUT_IMG_FONTS, "mod360_zhcn_p1g_added_sample512.png"), cols=32)
    save_full_sheet(mps3_p1, added_ps3_all, os.path.join(OUT_IMG_FONTS, "mod_all_2703_zhcn_p1_full_atlas.png"), cols=52)
    save_full_sheet(mps3_g, added_ps3_all, os.path.join(OUT_IMG_FONTS, "mod_all_2703_zhcn_p1g_full_atlas.png"), cols=52)

    # Also compute exact glyph bounding-box statistics (x, y, w, h) comparing JP orig vs Mod 360 added!
    def metric_stats(pf, codes):
        xs, ys, ws, hs, bszs = [], [], [], [], []
        d = pf["data"]
        for c in codes:
            o = pf["mbc_glyphs"][c]
            x, y, w, h = d[o], d[o + 1], d[o + 2], d[o + 3]
            xs.append(x); ys.append(y); ws.append(w); hs.append(h)
            bszs.append(4 + ((w >> 2) + 1) * h)
        n = len(codes)
        return {
            "count": n,
            "avg_x": round(sum(xs) / n, 2),
            "avg_y": round(sum(ys) / n, 2),
            "avg_w": round(sum(ws) / n, 2),
            "avg_h": round(sum(hs) / n, 2),
            "avg_bytes": round(sum(bszs) / n, 1),
            "total_glyph_bytes": sum(bszs),
        }

    kanji_jp = [c for c in jp_p1["mbc_codes"] if c >= 0x889F]
    return {
        "jp_orig_p1_kanji": metric_stats(jp_p1, kanji_jp),
        "jp_orig_p1g_kanji": metric_stats(jp_g, [c for c in jp_g["mbc_codes"] if c >= 0x889F]),
        "mod360_p1_added": metric_stats(m360_p1, added_360),
        "mod360_p1g_added": metric_stats(m360_g, added_360),
    }


def analyze_xex_and_container_porting():
    # 1. Exact default.xex BTX JPN sub-block capacity vs CN360 deduped size!
    xex_data = open(r"e:\Gemini\trustybell_analysis\work\default_jp_unpacked.xex", "rb").read()
    xex_blobs = find_btx(xex_data)

    # Load raw CN360 bytes per (file, blob, id)
    from build_triline_corpus import parse_csv_row
    cn360_raw = {}
    for ln in open(r"d:\1.39更新包\mods\trustybell_zhcn\assets\text\JPN.csv", "rb").read().split(b"\n"):
        if not ln.strip() or ln.startswith(b"#"):
            continue
        f = parse_csv_row(ln)
        if len(f) < 4 or f[0] == b"file":
            continue
        cn360_raw[(f[0].decode("latin1").lower().replace("\\", "/"), int(f[1] or 0), int(f[2]))] = f[3]

    xex_report = []
    fit_ok = 0
    fit_over = 0
    for b_idx, (off, langs) in enumerate(xex_blobs):
        # Measure exact original JPN sub-block string-pool size from raw BTX header
        first = struct.unpack_from(">I", xex_data, off + 4)[0]
        nlangs = struct.unpack_from(">I", xex_data, off + 12)[0]
        q = off + first
        jpn_sub_total = 0
        jpn_str_pool_orig = 0
        for _ in range(nlangs):
            fourcc = xex_data[q:q + 4]
            etab, nxt, str_sz, cnt = struct.unpack_from(">IIII", xex_data, q + 4)
            if fourcc == b"JPN ":
                jpn_sub_total = nxt  # available bytes up to next language sub-block
                jpn_str_pool_orig = str_sz
                break
            q += nxt
        jp_entries = langs.get("JPN ", {})
        # Build merged JPN entries (CN360 if present else original JP) and deduplicate strings!
        merged_unique = set()
        raw_sum_jp = 0
        raw_sum_cn = 0
        for sid, raw_jp in jp_entries.items():
            raw_sum_jp += len(raw_jp) + 1
            raw_new = cn360_raw.get(("default.xex", b_idx, sid), raw_jp)
            raw_sum_cn += len(raw_new) + 1
            merged_unique.add(raw_new)
        dedup_bytes = sum(len(s) + 1 for s in merged_unique)
        hdr_and_etab = 0x14 + len(jp_entries) * 8
        avail_pool = jpn_sub_total - hdr_and_etab if jpn_sub_total > hdr_and_etab else jpn_str_pool_orig
        fits = dedup_bytes <= avail_pool
        if fits:
            fit_ok += 1
        else:
            fit_over += 1
        xex_report.append({
            "blob": b_idx,
            "offset_hex": hex(off),
            "entries": len(jp_entries),
            "orig_sub_bytes": jpn_sub_total,
            "avail_str_pool": avail_pool,
            "jp_raw_sum": raw_sum_jp,
            "cn_raw_sum": raw_sum_cn,
            "cn_dedup_bytes": dedup_bytes,
            "delta_vs_avail": dedup_bytes - avail_pool,
            "fits_in_place": fits,
        })

    # 2. Check .e containers: how many grow vs fit in-place?
    jp_all = json.load(open(r"e:\Gemini\trustybell_analysis\work\jp_text_all.json", encoding="utf-8"))
    by_e_blob = {}
    for r in jp_all["records"]:
        if r["file"] == "default.xex":
            continue
        k = (r["file"], r["blob"])
        by_e_blob.setdefault(k, []).append((r["id"], bytes.fromhex(r["jp_hex"])))

    e_fit = 0
    e_grow = 0
    for (frel, bidx), items in by_e_blob.items():
        jp_u = set(raw for _, raw in items)
        cn_u = set(cn360_raw.get((frel, bidx, sid), raw) for sid, raw in items)
        jp_sz = sum(len(s) + 1 for s in jp_u)
        cn_sz = sum(len(s) + 1 for s in cn_u)
        if cn_sz <= jp_sz:
            e_fit += 1
        else:
            e_grow += 1

    # 3. Texture matching breakdown by mod (360 vs PS3) and container class!
    tex_man = json.load(open(r"e:\Gemini\trustybell_analysis\output\images\matched_pairs_manifest.json", encoding="utf-8"))
    jp_by_key = {(e["container"], str(e["index"])): e for e in tex_man["game_body"]}
    jp_by_container = {}
    for e in tex_man["game_body"]:
        jp_by_container.setdefault(e["container"], []).append(e)

    tex_audit = {}
    for label in ("360", "ps3"):
        c_stats = Counter()
        cfdata_exact = 0
        cfdata_dim_diff = 0
        cfdata_missing = 0
        for m in tex_man["mod_meta"][label]:
            c = m["container"]
            c_jp = "title.bmd" if c == "title_jpn.bmd" else c
            hit = jp_by_key.get((c_jp, m["tex_key"]))
            if c.startswith("cfdata/"):
                if hit and hit["width"] == m["width"] and hit["height"] == m["height"]:
                    cfdata_exact += 1
                elif hit:
                    cfdata_dim_diff += 1
                else:
                    cfdata_missing += 1
            if hit and hit["width"] == m["width"] and hit["height"] == m["height"]:
                c_stats["exact_idx_and_dim"] += 1
            elif hit:
                c_stats["idx_exists_dim_diff"] += 1
            elif c_jp in jp_by_container:
                c_stats["container_exists_idx_oob"] += 1
            else:
                c_stats["container_not_in_jp"] += 1
        tex_audit[label] = {
            "total_pngs": len(tex_man["mod_meta"][label]),
            "breakdown": dict(c_stats),
            "cfdata_exact": cfdata_exact,
            "cfdata_dim_diff": cfdata_dim_diff,
            "cfdata_missing": cfdata_missing,
        }

    return {
        "xex_blobs_fit_in_place": fit_ok,
        "xex_blobs_overflow": fit_over,
        "xex_blob_details": xex_report,
        "e_blobs_fit_in_place": e_fit,
        "e_blobs_need_resize": e_grow,
        "texture_audit": tex_audit,
    }


def main():
    rt1 = test_font_roundtrip(r"e:\Gemini\trustybell_analysis\work\jp_unpacked\p1.fnt", "JP_orig_p1")
    rt2 = test_font_roundtrip(r"e:\Gemini\trustybell_analysis\work\jp_unpacked\p1_g.fnt", "JP_orig_p1_g")
    rt3 = test_font_roundtrip(r"d:\1.39更新包\mods\trustybell_zhcn\assets\p1.fnt", "MOD360_p1")
    rt4 = test_font_roundtrip(r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\p1.fnt", "MODPS3_p1")

    font_metrics = build_font_comparison_images()
    port_audit = analyze_xex_and_container_porting()

    full_audit = {
        "font_roundtrip_exact": {"jp_p1": rt1, "jp_p1_g": rt2, "mod360_p1": rt3, "modps3_p1": rt4},
        "font_metrics": font_metrics,
        "port_audit": port_audit,
    }
    out_json = os.path.join(OUT_ANALYSIS, "porting_and_font_audit.json")
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(full_audit, f, ensure_ascii=False, indent=2)

    print("\n=== PORTING AUDIT HIGHLIGHTS ===")
    print(f"default.xex BTX blobs fitting in-place (with dedup): {port_audit['xex_blobs_fit_in_place']}/23 (overflow: {port_audit['xex_blobs_overflow']})")
    for b in port_audit["xex_blob_details"]:
        if not b["fits_in_place"]:
            print(f"  OVERFLOW blob {b['blob']}: avail={b['avail_str_pool']} need={b['cn_dedup_bytes']} (+{b['delta_vs_avail']} B)")
    print(f".e BTX blobs: fit_in_place={port_audit['e_blobs_fit_in_place']}, need_resize={port_audit['e_blobs_need_resize']}")
    print("Texture audit:", json.dumps(port_audit["texture_audit"], indent=2))
    print("Font metrics:", json.dumps(font_metrics, indent=2))
    print(f"Saved {out_json}")


if __name__ == "__main__":
    main()
