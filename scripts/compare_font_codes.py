import struct, os
import sys
sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from decode_fonts_verified import parse_font

jp = parse_font(r"e:\Gemini\trustybell_analysis\work\jp_unpacked\p1.fnt")
m360 = parse_font(r"d:\1.39更新包\mods\trustybell_zhcn\assets\p1.fnt")
mps3 = parse_font(r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\p1.fnt")

def glyph_bytes(pf, c):
    o = pf["mbc_glyphs"][c]
    d = pf["data"]
    w, h = d[o+2], d[o+3]
    sz = 4 + ((w >> 2) + 1) * h
    return d[o:o+sz]

same_jp_360 = 0
diff_jp_360 = []
for c in jp["mbc_codes"]:
    if glyph_bytes(jp, c) == glyph_bytes(m360, c):
        same_jp_360 += 1
    else:
        diff_jp_360.append(c)

print(f"JP codes in MOD360: {same_jp_360}/{len(jp['mbc_codes'])} IDENTICAL byte-for-byte, {len(diff_jp_360)} DIFFERENT!")
print("First 30 different JP codes:", [hex(c) for c in diff_jp_360[:30]])

added_360 = sorted(set(m360["mbc_codes"]) - set(jp["mbc_codes"]))
added_ps3_extra = sorted(set(mps3["mbc_codes"]) - set(m360["mbc_codes"]))
print(f"MOD360 added codes (not in JP): {len(added_360)}, range {hex(added_360[0])}..{hex(added_360[-1])}")
print(f"MODPS3 extra codes (not in MOD360): {len(added_ps3_extra)}, range {hex(added_ps3_extra[0])}..{hex(added_ps3_extra[-1])}")

# Also check diff between MOD360 and MODPS3 on shared codes
diff_360_ps3 = [c for c in m360["mbc_codes"] if glyph_bytes(m360, c) != glyph_bytes(mps3, c)]
print(f"Shared codes differing between MOD360 and MODPS3: {len(diff_360_ps3)} -> {[hex(c) for c in diff_360_ps3[:20]]}")

# Check NotoSansSC-zh-subset.ttf cmap!
try:
    from fontTools.ttLib import TTFont
    ttf = TTFont(r"d:\1.39更新包\mods\trustybell_zhcn\fonts\NotoSansSC-zh-subset.ttf")
    cmap = ttf.getBestCmap()
    print(f"NotoSansSC-zh-subset.ttf cmap count: {len(cmap)}")
    hanzi = sorted(cp for cp in cmap if cp >= 0x2000)
    print(f"  cp >= 0x2000: {len(hanzi)}, sample: {''.join(chr(x) for x in hanzi[:50])}")
except ImportError:
    print("fontTools not installed; parsing TTF cmap manually")
    # Quick manual cmap parser
    raw = open(r"d:\1.39更新包\mods\trustybell_zhcn\fonts\NotoSansSC-zh-subset.ttf", "rb").read()
    num_tables = struct.unpack(">H", raw[4:6])[0]
    tables = {}
    for i in range(num_tables):
        tag = raw[12+i*16:16+i*16]
        off, length = struct.unpack(">II", raw[20+i*16:28+i*16])
        tables[tag] = (off, length)
    cmap_off = tables[b"cmap"][0]
    nsub = struct.unpack(">H", raw[cmap_off+2:cmap_off+4])[0]
    for i in range(nsub):
        pid, eid, sub_off = struct.unpack(">HHI", raw[cmap_off+4+i*8:cmap_off+12+i*8])
        fmt = struct.unpack(">H", raw[cmap_off+sub_off:cmap_off+sub_off+2])[0]
        print(f"  cmap subtable pid={pid} eid={eid} fmt={fmt}")
        if fmt == 4 and pid == 3:
            seg2 = struct.unpack(">H", raw[cmap_off+sub_off+6:cmap_off+sub_off+8])[0]
            seg = seg2 // 2
            base = cmap_off + sub_off + 14
            ends = struct.unpack(f">{seg}H", raw[base:base+seg2])
            starts = struct.unpack(f">{seg}H", raw[base+seg2+2:base+2*seg2+2])
            cps = []
            for s, e in zip(starts, ends):
                if s == 0xFFFF: continue
                cps.extend(range(s, e+1))
            print(f"    fmt4 total codepoints: {len(cps)}, sample>=0x4e00: {''.join(chr(x) for x in cps if x>=0x4e00)[:60]}")

# Also check ALL unique 2-byte codes used in 360 JPN.csv and PS3 JPN.csv!
for label, csvp, pf in [
    ("360_csv", r"d:\1.39更新包\mods\trustybell_zhcn\assets\text\JPN.csv", m360),
    ("ps3_csv", r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\text\JPN.csv", mps3),
]:
    raw = open(csvp, "rb").read()
    used_mbc = set()
    for line in raw.splitlines()[1:]:
        parts = line.split(b",", 3)
        if len(parts) < 4: continue
        t = parts[3]
        i = 0
        while i < len(t):
            b = t[i]
            if (0x81 <= b <= 0x9F) or (0xE0 <= b <= 0xFC):
                if i + 1 < len(t):
                    used_mbc.add((b << 8) | t[i+1])
                    i += 2
                    continue
            i += 1
    in_jp = len(used_mbc & set(jp["mbc_codes"]))
    in_added = len(used_mbc - set(jp["mbc_codes"]))
    in_font = len(used_mbc & set(pf["mbc_codes"]))
    print(f"[{label}] unique 2-byte codes used: {len(used_mbc)} (in_font={in_font}, in_JP_orig_codes={in_jp}, in_added_codes={in_added})")
