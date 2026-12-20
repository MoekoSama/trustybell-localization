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

    bc_off = 0x14
    assert data[bc_off:bc_off + 4] == b"BC  "
    bc_size = struct.unpack(">I", data[bc_off + 4:bc_off + 8])[0]
    bc_offs = struct.unpack(">256I", data[bc_off + 8:bc_off + 8 + 1024])
    bc_glyphs = {code: bc_off + rel for code, rel in enumerate(bc_offs) if rel != 0}

    mbc_off = bc_off + bc_size
    assert data[mbc_off:mbc_off + 4] == b"MBC "
    mbc_size, mbc_count = struct.unpack(">II", data[mbc_off + 4:mbc_off + 12])
    tabl_off = mbc_off + 12
    assert data[tabl_off:tabl_off + 4] == b"TABL"
    tabl_size = struct.unpack(">I", data[tabl_off + 4:tabl_off + 8])[0]
    codes = struct.unpack(f">{mbc_count}H", data[tabl_off + 8:tabl_off + 8 + mbc_count * 2])

    data_chunk_off = tabl_off + tabl_size
    assert data[data_chunk_off:data_chunk_off + 4] == b"DATA"
    data_chunk_size = struct.unpack(">I", data[data_chunk_off + 4:data_chunk_off + 8])[0]
    mbc_offs = struct.unpack(f">{mbc_count}I", data[data_chunk_off + 8:data_chunk_off + 8 + mbc_count * 4])
    mbc_glyphs = {c: data_chunk_off + rel for c, rel in zip(codes, mbc_offs) if rel != 0}

    return {
        "data": data,
        "cell_w": cell_w,
        "cell_h": cell_h,
        "pal": pal,
        "bc_off": bc_off,
        "bc_size": bc_size,
        "bc_glyphs": bc_glyphs,
        "mbc_off": mbc_off,
        "mbc_size": mbc_size,
        "mbc_codes": codes,
        "mbc_glyphs": mbc_glyphs,
        "data_chunk_off": data_chunk_off,
        "data_chunk_size": data_chunk_size,
    }


def decode_glyph(data, off, cell_w=48, cell_h=48):
    x, y, w, h = data[off], data[off + 1], data[off + 2], data[off + 3]
    stride = (w >> 2) + 1
    img = Image.new("L", (cell_w, cell_h), 0)
    px = img.load()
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


def verify_all_glyphs(pf, label):
    data = pf["data"]
    # Check BC
    bc_offs = sorted(set(pf["bc_glyphs"].values()))
    bc_bad = 0
    for i in range(len(bc_offs) - 1):
        o = bc_offs[i]
        w, h = data[o + 2], data[o + 3]
        pred = 4 + ((w >> 2) + 1) * h
        actual = bc_offs[i + 1] - o
        if pred != actual:
            bc_bad += 1
    # Check MBC
    mbc_offs = sorted(set(pf["mbc_glyphs"].values()))
    mbc_bad = 0
    bad_examples = []
    for i in range(len(mbc_offs) - 1):
        o = mbc_offs[i]
        w, h = data[o + 2], data[o + 3]
        pred = 4 + ((w >> 2) + 1) * h
        actual = mbc_offs[i + 1] - o
        if pred != actual:
            mbc_bad += 1
            if len(bad_examples) < 5:
                bad_examples.append((o, (data[o], data[o+1], w, h), actual, pred))
    print(f"[{label}] BC={len(bc_offs)} (bad={bc_bad}), MBC={len(mbc_offs)} (bad={mbc_bad}) examples={bad_examples}")


def render_sheet(pf, codes_subset, out_path, cols=16, cell=48):
    rows = (len(codes_subset) + cols - 1) // cols
    sheet = Image.new("L", (cols * cell, rows * cell), 20)
    data = pf["data"]
    glyphs = pf["mbc_glyphs"]
    for idx, c in enumerate(codes_subset):
        if c not in glyphs:
            continue
        gimg, _ = decode_glyph(data, glyphs[c], cell, cell)
        sheet.paste(gimg, ((idx % cols) * cell, (idx // cols) * cell))
    sheet.save(out_path)


def main():
    fonts = [
        ("jp_p1", r"e:\Gemini\trustybell_analysis\work\jp_unpacked\p1.fnt"),
        ("jp_p1_g", r"e:\Gemini\trustybell_analysis\work\jp_unpacked\p1_g.fnt"),
        ("mod360_p1", r"d:\1.39更新包\mods\trustybell_zhcn\assets\p1.fnt"),
        ("mod360_p1_g", r"d:\1.39更新包\mods\trustybell_zhcn\assets\p1_g.fnt"),
        ("modps3_p1", r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\p1.fnt"),
        ("modps3_p1_g", r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\p1_g.fnt"),
    ]
    for label, p in fonts:
        pf = parse_font(p)
        verify_all_glyphs(pf, label)
        codes = pf["mbc_codes"]
        render_sheet(pf, codes[:128], os.path.join(OUT_DIR, f"{label}_0000.png"), cols=16)
        render_sheet(pf, codes[500:628], os.path.join(OUT_DIR, f"{label}_0500.png"), cols=16)
        if len(codes) > 3600:
            render_sheet(pf, codes[3600:3728], os.path.join(OUT_DIR, f"{label}_3600.png"), cols=16)
    print("Done rendering verified sheets.")


if __name__ == "__main__":
    main()
