import os
import struct

def main():
    # 1. Inspect both JPN.csv
    for label, csvp in [
        ("360_zhcn", r"d:\1.39更新包\mods\trustybell_zhcn\assets\text\JPN.csv"),
        ("ps3_zhcn", r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\text\JPN.csv"),
    ]:
        raw = open(csvp, "rb").read()
        lines = raw.splitlines()
        print(f"=== CSV {label}: {len(raw):,} B, {len(lines):,} lines ===")
        for i, ln in enumerate(lines[:5]):
            print(f"  [{i}] len={len(ln)} head={ln[:65]!r}")
            if len(ln) > 40:
                print(f"       hex={ln[40:100].hex(' ')}")

    # 2. Inspect FONT format of mod p1.fnt and p1_g.fnt
    for label, fp in [
        ("360_p1", r"d:\1.39更新包\mods\trustybell_zhcn\assets\p1.fnt"),
        ("360_p1_g", r"d:\1.39更新包\mods\trustybell_zhcn\assets\p1_g.fnt"),
        ("ps3_p1", r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\p1.fnt"),
        ("ps3_p1_g", r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\p1_g.fnt"),
    ]:
        data = open(fp, "rb").read()
        magic = data[:4]
        fsize, u1, u2, w, h = struct.unpack(">IHHHH", data[4:16])
        pal = data[16:20]
        tag = data[20:24]
        data_off = struct.unpack(">I", data[24:28])[0]
        table_len = data_off - 0x1C
        n_u32 = table_len // 4
        vals = struct.unpack(f">{n_u32}I", data[0x1C:data_off])
        nonzero = [(i, v) for i, v in enumerate(vals) if v != 0]
        print(f"=== FONT {label}: magic={magic} fsize={fsize} (actual={len(data)}) u1={u1:#x} u2={u2:#x} {w}x{h} pal={pal.hex()} tag={tag} data_off={data_off:#x} ===")
        print(f"  table_u32={n_u32}, nonzero={len(nonzero)}, first5={nonzero[:5]}, last5={nonzero[-5:]}")
        if nonzero:
            off0 = data_off + nonzero[0][1]
            print(f"  sample glyph@{off0:#x}: {data[off0:off0+32].hex(' ')}")
            # Check spacing between consecutive offsets
            diffs = [nonzero[k+1][1] - nonzero[k][1] for k in range(min(15, len(nonzero)-1))]
            print(f"  first 15 offset diffs: {diffs}")

    # 3. Inspect index.vmtoc entries
    vmtoc = open(r"d:\Trusty Bell - Chopin no Yume (Japan)\index.vmtoc", "rb").read()
    print(f"=== index.vmtoc: {len(vmtoc)} bytes, 48B entries = {len(vmtoc)/48} ===")
    methods = {}
    for i in range(len(vmtoc) // 48):
        ent = vmtoc[i*48:(i+1)*48]
        name = ent[:32].split(b"\x00", 1)[0].decode("ascii", "replace")
        uncomp_sz, method, c, crc = struct.unpack(">IIII", ent[32:48])
        methods[method] = methods.get(method, 0) + 1
        if i < 12 or name.lower() in ("p1.fnt", "p1_g.fnt", "title.bmd", "btldata\\script\\tutorial\\t0002.e"):
            print(f"  [{i:4d}] {name:32s} uncomp={uncomp_sz:10d} method={method:#x} c={c:#x} crc={crc:#010x}")
    print("  Method histogram:", {hex(k): v for k, v in methods.items()})

if __name__ == "__main__":
    main()
