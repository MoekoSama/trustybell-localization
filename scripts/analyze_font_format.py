import struct
import os

def inspect_font(label, path):
    data = open(path, "rb").read()
    magic = data[:4]
    fsize, u1, u2, w, h = struct.unpack(">IHHHH", data[4:16])
    pal = list(data[16:20])
    tag = data[20:24]
    bc_size = struct.unpack(">I", data[24:28])[0]
    print(f"\n================ {label} ({path}) ================")
    print(f"size={len(data)} (hdr={fsize}), u1={u1:#x}, u2={u2:#x}, cell={w}x{h}, pal={pal}, tag={tag}, bc_size={bc_size:#x} ({bc_size})")
    # Look around 0x18 + bc_size (or 0x14 + bc_size)
    for base in (0x14, 0x18, 0x1c, 0x00):
        pos = base + bc_size
        if pos + 32 <= len(data):
            print(f"  base {base:#x} + bc_size = {pos:#x}: {data[pos:pos+32].hex(' ')} | asc={data[pos:pos+16]!r}")
    # Inspect offsets at 0x1c..0x1c+256*4
    offs = struct.unpack(">256I", data[0x1c:0x1c + 256*4])
    nz = [(i, o) for i, o in enumerate(offs) if o != 0]
    print(f"  ASCII table (0x1c..0x41c): {len(nz)} non-zero entries, first 10={nz[:10]}")
    # Wait: 0x14 + 0x408 = 0x41c! Let's check what is at 0x41c!
    print(f"  bytes at 0x41c: {data[0x41c:0x41c+64].hex(' ')}")
    print(f"  bytes at 0x41c+92: {data[0x41c+92:0x41c+92+32].hex(' ')}")
    # Check what tag appears after BC section!
    # Search for ASCII 4-char tags like 'SJIS', 'KNJI', 'WIDE', 'CHAR', 'GLY ', 'BC  ', etc.
    for tag_off in (0x14 + bc_size, 0x18 + bc_size, 0x1c + bc_size):
        if tag_off + 16 <= len(data):
            chunk_tag = data[tag_off:tag_off+4]
            chunk_sz = struct.unpack(">I", data[tag_off+4:tag_off+8])[0]
            print(f"  @{tag_off:#x}: tag={chunk_tag!r}, next_u32={chunk_sz:#x} ({chunk_sz})")

    # Specifically inspect the second section (around 0x7b90 or 0x981c)
    s2 = 0x14 + bc_size
    if s2 + 32 <= len(data):
        print(f"  Section 2 @ {s2:#x}: {data[s2:s2+32].hex(' ')}")
        s2_tag = data[s2:s2+4]
        s2_sz = struct.unpack(">I", data[s2+4:s2+8])[0]
        print(f"  s2_tag={s2_tag!r}, s2_sz={s2_sz:#x}, s2+s2_sz={s2+s2_sz:#x} (file len={len(data):#x})")
        # Look at s2+8..s2+8+64
        s2_u32 = struct.unpack(">16I", data[s2+8:s2+72])
        print(f"  s2 u32[0..15]: {[hex(x) for x in s2_u32]}")
        # Find where 0x8140..0x9fff Shift-JIS codes appear in s2!
        sjis_start = data.find(b'\x81\x40', s2, s2 + 0x20000)
        print(f"  first 0x8140 after s2: {hex(sjis_start) if sjis_start>=0 else None} (delta={hex(sjis_start-s2) if sjis_start>=0 else None})")
        if sjis_start >= 0:
            print(f"  before 0x8140: {data[sjis_start-32:sjis_start].hex(' ')}")
            print(f"  at 0x8140    : {data[sjis_start:sjis_start+64].hex(' ')}")

for label, p in [
    ("JP_orig_p1", r"e:\Gemini\trustybell_analysis\work\jp_unpacked\p1.fnt"),
    ("JP_orig_p1_g", r"e:\Gemini\trustybell_analysis\work\jp_unpacked\p1_g.fnt"),
    ("MOD_360_p1", r"d:\1.39更新包\mods\trustybell_zhcn\assets\p1.fnt"),
    ("MOD_360_p1_g", r"d:\1.39更新包\mods\trustybell_zhcn\assets\p1_g.fnt"),
    ("MOD_PS3_p1", r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\p1.fnt"),
    ("MOD_PS3_p1_g", r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\p1_g.fnt"),
]:
    inspect_font(label, p)
