import os
import struct
from PIL import Image

OUT_DIR = r"e:\Gemini\trustybell_analysis\work\font_decode"
os.makedirs(OUT_DIR, exist_ok=True)


def parse_font(path):
    data = open(path, "rb").read()
    assert data[:4] == b"FONT"
    fsize, u1, u2, cell_w, cell_h = struct.unpack(">IHHHH", data[4:16])
    pal = list(data[16:20])

    # Section 1: BC
    bc_off = 0x14
    assert data[bc_off:bc_off + 4] == b"BC  "
    bc_size = struct.unpack(">I", data[bc_off + 4:bc_off + 8])[0]
    bc_offs = struct.unpack(">256I", data[bc_off + 8:bc_off + 8 + 1024])
    bc_glyphs = {}
    for code, rel in enumerate(bc_offs):
        if rel != 0:
            bc_glyphs[code] = bc_off + rel

    # Section 2: MBC
    mbc_off = bc_off + bc_size
    assert data[mbc_off:mbc_off + 4] == b"MBC "
    mbc_size, mbc_count = struct.unpack(">II", data[mbc_off + 4:mbc_off + 12])
    tabl_off = mbc_off + 12
    assert data[tabl_off:tabl_off + 4] == b"TABL"
    tabl_size = struct.unpack(">I", data[tabl_off + 4:tabl_off + 8])[0]
    codes = struct.unpack(f">{mbc_count}H", data[tabl_off + 8:tabl_off + 8 + mbc_count * 2])

    after_tabl = tabl_off + tabl_size
    # Check what follows TABL
    tag_after = data[after_tabl:after_tabl + 4]
    mbc_glyphs = {}
    if tag_after.isalpha() or tag_after[:3].isalpha():
        print(f"  [{os.path.basename(path)}] after TABL @{after_tabl:#x}: tag={tag_after!r} hdr={data[after_tabl:after_tabl+16].hex(' ')}")
        offs_base = after_tabl + 8
        mbc_offs = struct.unpack(f">{mbc_count}I", data[offs_base:offs_base + mbc_count * 4])
        for c, rel in zip(codes, mbc_offs):
            if rel != 0:
                mbc_glyphs[c] = after_tabl + rel
    else:
        # Directly u32be offset table relative to mbc_off or after_tabl?
        mbc_offs = struct.unpack(f">{mbc_count}I", data[after_tabl:after_tabl + mbc_count * 4])
        first_rel = next((r for r in mbc_offs if r != 0), 0)
        print(f"  [{os.path.basename(path)}] after TABL @{after_tabl:#x}: raw u32 table, first_rel={first_rel:#x}, tabl_size+12={tabl_size+12:#x}, table_end_rel_mbc={after_tabl + mbc_count*4 - mbc_off:#x}")
        # Determine base
        if first_rel == after_tabl + mbc_count * 4 - mbc_off:
            base = mbc_off
        elif first_rel == mbc_count * 4:
            base = after_tabl
        else:
            base = mbc_off
            print(f"    NOTE: first_rel={first_rel:#x}, expected_mbc={after_tabl + mbc_count*4 - mbc_off:#x}, expected_after={mbc_count*4:#x}")
        for c, rel in zip(codes, mbc_offs):
            if rel != 0:
                mbc_glyphs[c] = base + rel

    return {
        "data": data,
        "cell_w": cell_w,
        "cell_h": cell_h,
        "pal": pal,
        "bc_glyphs": bc_glyphs,
        "mbc_codes": codes,
        "mbc_glyphs": mbc_glyphs,
        "mbc_off": mbc_off,
        "after_tabl": after_tabl,
    }


def decode_glyph(data, off, cell_w=48, cell_h=48, stride_mode="even"):
    x, y, w, h = data[off], data[off + 1], data[off + 2], data[off + 3]
    if stride_mode == "even":
        stride = ((w + 7) // 8) * 2
    elif stride_mode == "byte":
        stride = (w + 3) // 4
    elif stride_mode == "u32":
        stride = ((w + 15) // 16) * 4
    img = Image.new("L", (cell_w, cell_h), 0)
    px = img.load()
    # Map 2-bit values 0,1,2,3 -> 0, 85, 170, 255
    lut = (0, 85, 170, 255)
    p = off + 4
    for row in range(h):
        if y + row >= cell_h:
            break
        row_bytes = data[p + row * stride:p + (row + 1) * stride]
        for col in range(w):
            if x + col >= cell_w:
                break
            b = row_bytes[col >> 2]
            val = (b >> (6 - 2 * (col & 3))) & 3
            px[x + col, y + row] = lut[val]
    return img, (x, y, w, h, stride)


def check_stride(parsed, label):
    data = parsed["data"]
    offs = sorted(parsed["mbc_glyphs"].values())
    mismatches = {"even": 0, "byte": 0, "u32": 0}
    sample_bad = []
    for i in range(min(500, len(offs) - 1)):
        o = offs[i]
        actual = offs[i + 1] - o
        x, y, w, h = data[o], data[o + 1], data[o + 2], data[o + 3]
        for mode, s in [("even", ((w + 7) // 8) * 2), ("byte", (w + 3) // 4), ("u32", ((w + 15) // 16) * 4)]:
            pred = 4 + s * h
            if pred != actual:
                mismatches[mode] += 1
                if mode == "even" and len(sample_bad) < 5:
                    sample_bad.append((o, (x, y, w, h), actual, pred))
    print(f"  [{label}] stride mismatches over 500 MBC glyphs: {mismatches}, sample_bad_even={sample_bad}")


def render_sheet(parsed, codes_subset, out_path, cols=32, cell=48, stride_mode="byte"):
    rows = (len(codes_subset) + cols - 1) // cols
    sheet = Image.new("L", (cols * cell, rows * cell), 24)
    data = parsed["data"]
    glyphs = parsed["mbc_glyphs"]
    for idx, c in enumerate(codes_subset):
        if c not in glyphs:
            continue
        gimg, _ = decode_glyph(data, glyphs[c], cell, cell, stride_mode=stride_mode)
        gx = (idx % cols) * cell
        gy = (idx // cols) * cell
        sheet.paste(gimg, (gx, gy))
    sheet.save(out_path)
    print(f"  Saved sheet: {out_path} ({sheet.size})")


def main():
    fonts = [
        ("jp_p1", r"e:\Gemini\trustybell_analysis\work\jp_unpacked\p1.fnt"),
        ("jp_p1_g", r"e:\Gemini\trustybell_analysis\work\jp_unpacked\p1_g.fnt"),
        ("mod360_p1", r"d:\1.39更新包\mods\trustybell_zhcn\assets\p1.fnt"),
        ("mod360_p1_g", r"d:\1.39更新包\mods\trustybell_zhcn\assets\p1_g.fnt"),
        ("modps3_p1", r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\p1.fnt"),
        ("modps3_p1_g", r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\p1_g.fnt"),
    ]
    parsed_all = {}
    for label, p in fonts:
        print(f"\n=== {label} ===")
        pf = parse_font(p)
        parsed_all[label] = pf
        print(f"  cell={pf['cell_w']}x{pf['cell_h']} BC={len(pf['bc_glyphs'])} MBC_codes={len(pf['mbc_codes'])} MBC_glyphs={len(pf['mbc_glyphs'])}")
        print(f"  first 12 MBC codes: {[hex(c) for c in pf['mbc_codes'][:12]]}")
        print(f"  last  12 MBC codes: {[hex(c) for c in pf['mbc_codes'][-12:]]}")
        check_stride(pf, label)

    # Compare codepoint sets
    jp_c = set(parsed_all["jp_p1"]["mbc_codes"])
    m360_c = set(parsed_all["mod360_p1"]["mbc_codes"])
    mps3_c = set(parsed_all["modps3_p1"]["mbc_codes"])
    print("\n=== MBC Codepoint Set Comparison (p1.fnt) ===")
    print(f"  JP={len(jp_c)}, MOD360={len(m360_c)}, MODPS3={len(mps3_c)}")
    print(f"  JP & MOD360 = {len(jp_c & m360_c)}, MOD360 - JP = {len(m360_c - jp_c)}")
    print(f"  MOD360 & MODPS3 = {len(m360_c & mps3_c)}, MOD360 - MODPS3 = {len(m360_c - mps3_c)}, MODPS3 - MOD360 = {len(mps3_c - m360_c)}")

    # Check if shared codes in MOD360 and MODPS3 have identical glyph bitmaps!
    shared = sorted(m360_c & mps3_c)
    same_bmp = 0
    for c in shared:
        o1 = parsed_all["mod360_p1"]["mbc_glyphs"][c]
        o2 = parsed_all["modps3_p1"]["mbc_glyphs"][c]
        d1 = parsed_all["mod360_p1"]["data"]
        d2 = parsed_all["modps3_p1"]["data"]
        h1 = d1[o1:o1 + 4]
        h2 = d2[o2:o2 + 4]
        if h1 == h2:
            w, h = h1[2], h1[3]
            s = ((w + 7) // 8) * 2
            if d1[o1:o1 + 4 + s * h] == d2[o2:o2 + 4 + s * h]:
                same_bmp += 1
    print(f"  MOD360 vs MODPS3 identical glyph bitmaps on shared codes: {same_bmp}/{len(shared)}")

    # Render sample contact sheets (first 256 MBC glyphs + 256 kanji-area glyphs)
    for label in ["jp_p1", "jp_p1_g", "mod360_p1", "mod360_p1_g", "modps3_p1"]:
        pf = parsed_all[label]
        codes = pf["mbc_codes"]
        # Pick 256 glyphs starting around index 0 and 256 around index 500 (kanji/hanzi)
        render_sheet(pf, codes[:256], os.path.join(OUT_DIR, f"{label}_sample_0000.png"), cols=16, stride_mode="even")
        render_sheet(pf, codes[500:756], os.path.join(OUT_DIR, f"{label}_sample_0500.png"), cols=16, stride_mode="even")
        if len(codes) > 3600:
            render_sheet(pf, codes[3600:3856], os.path.join(OUT_DIR, f"{label}_sample_3600.png"), cols=16, stride_mode="even")


if __name__ == "__main__":
    main()
