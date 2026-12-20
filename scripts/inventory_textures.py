import json
import os
import struct
import time

UNPACKED = r"e:\Gemini\trustybell_analysis\work\jp_unpacked"
MOD360 = r"d:\1.39更新包\mods\trustybell_zhcn\assets"
MODPS3 = r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets"

FMT_NAMES = {6: "RGBA8", 18: "DXT1", 19: "DXT3", 20: "DXT5"}


def parse_ntx2(data: bytes, offset: int):
    avail = len(data) - offset
    if avail < 0x80:
        return None
    if data[offset + 8:offset + 12] != b"XPR2" or data[offset + 24:offset + 28] != b"TX2D":
        return None
    chunk_size = struct.unpack_from(">I", data, offset + 4)[0]
    xpr2_hdr_size = struct.unpack_from(">I", data, offset + 0x0C)[0]
    pix_size = struct.unpack_from(">I", data, offset + 0x10)[0]
    name_size = struct.unpack_from(">I", data, offset + 0x1C)[0]
    if chunk_size < 0x80 or chunk_size > avail or pix_size == 0 or pix_size > chunk_size:
        return None
    header_end = offset + 8 + xpr2_hdr_size
    pix_abs = (header_end + 0xFFF) & ~0xFFF
    if pix_abs < offset or (pix_abs - offset) + pix_size > chunk_size:
        return None
    fetch = offset + 0x18 + name_size + 0x18
    if fetch + 24 > len(data):
        return None
    w0, w1, w2 = struct.unpack_from(">III", data, fetch)
    fmt_id = w1 & 0x3F
    fmt = FMT_NAMES.get(fmt_id, f"UNK_{fmt_id}")
    width = (w2 & 0x1FFF) + 1
    height = ((w2 >> 13) & 0x1FFF) + 1
    if width > 8192 or height > 8192:
        return None
    endianness = (w1 >> 6) & 3
    tiled = ((w0 >> 31) & 1) != 0
    pitch_macro_tiles = max(1, (((w0 >> 22) & 0x1FF) * 32 // 4) // 32)
    name_raw = data[offset + 0x2C:offset + 0x2C + min(32, avail - 0x2C)]
    name = name_raw.split(b"\x00", 1)[0].decode("ascii", "replace")
    return {
        "kind": "NTX2",
        "offset": offset,
        "chunk_size": chunk_size,
        "pix_offset": pix_abs - offset,
        "pix_size": pix_size,
        "format": fmt,
        "fmt_id": fmt_id,
        "width": width,
        "height": height,
        "endianness": endianness,
        "tiled": tiled,
        "pitch_macro_tiles": pitch_macro_tiles,
        "name": name,
    }


def parse_ntex(data: bytes, offset: int):
    avail = len(data) - offset
    if avail < 136:
        return None
    chunk_size = struct.unpack_from(">I", data, offset + 4)[0]
    if chunk_size < 136 or chunk_size > avail:
        return None
    dds = offset + 8
    if data[dds:dds + 4] != b"DDS ":
        return None
    height = struct.unpack_from("<I", data, dds + 12)[0]
    width = struct.unpack_from("<I", data, dds + 16)[0]
    if width == 0 or height == 0 or width > 8192 or height > 8192:
        return None
    pf_flags = struct.unpack_from("<I", data, dds + 80)[0]
    fourcc = data[dds + 84:dds + 88].decode("ascii", "replace")
    rgb_bits, rmask, gmask, bmask, amask = struct.unpack_from("<IIIII", data, dds + 88)
    if (pf_flags & 0x4) and fourcc in ("DXT1", "DXT3", "DXT5"):
        fmt = fourcc
    elif (pf_flags & 0x80000) and rgb_bits == 16 and rmask == 0xFF and gmask == 0xFF00:
        fmt = "V8U8"
    elif (pf_flags & 0x40) and rgb_bits == 32:
        if rmask == 0x00FF0000 and gmask == 0x0000FF00 and bmask == 0x000000FF:
            fmt = "BGRA8"
        elif rmask == 0x000000FF and gmask == 0x0000FF00 and bmask == 0x00FF0000:
            fmt = "RGBA8"
        else:
            fmt = f"DDS_RGB32_{rmask:x}_{gmask:x}_{bmask:x}"
    else:
        fmt = f"DDS_UNK_{pf_flags:x}_{rgb_bits}"
    return {
        "kind": "NTEX",
        "offset": offset,
        "chunk_size": chunk_size,
        "pix_offset": 136,
        "pix_size": chunk_size - 136,
        "format": fmt,
        "width": width,
        "height": height,
        "endianness": 0,
        "tiled": False,
        "pitch_macro_tiles": 1,
        "name": "",
    }


def find_textures(data: bytes):
    found = []
    pos = 0
    n = len(data)
    while pos + 8 <= n:
        i1 = data.find(b"NTX2", pos)
        i2 = data.find(b"NTEX", pos)
        if i1 < 0 and i2 < 0:
            break
        if i1 >= 0 and (i2 < 0 or i1 < i2):
            off = i1
            ref = parse_ntx2(data, off)
        else:
            off = i2
            ref = parse_ntex(data, off)
        if ref:
            found.append(ref)
            pos = off + ref["chunk_size"]
        else:
            pos = off + 4
    return found


def list_mod_pngs(mod_assets_dir):
    out = []
    for r, dirs, files in os.walk(mod_assets_dir):
        for f in sorted(files):
            if f.lower().endswith(".png"):
                full = os.path.join(r, f)
                rel = os.path.relpath(full, mod_assets_dir).replace("\\", "/")
                out.append(rel)
    return out


def main():
    t0 = time.time()
    p360 = list_mod_pngs(MOD360)
    pps3 = list_mod_pngs(MODPS3)
    print(f"Mod 360 PNGs: {len(p360)}, Mod PS3 PNGs: {len(pps3)}")

    # Extract container names touched by either mod
    mod_containers = set()
    for p in p360 + pps3:
        # e.g. appkeep.bmd/textures/228.png -> appkeep.bmd
        c = p.split("/textures/")[0].lower()
        mod_containers.add(c)
    print(f"Unique containers with texture overrides in mods: {len(mod_containers)}")

    # Scan ALL unpacked JP files
    total_tex = 0
    by_ext = {}
    fmt_counts = {}
    mod_container_tex = {}
    for r, dirs, files in os.walk(UNPACKED):
        for fn in sorted(files):
            ext = os.path.splitext(fn)[1].lower()
            if ext not in (".e", ".bmd", ".bop"):
                continue
            full = os.path.join(r, fn)
            rel = os.path.relpath(full, UNPACKED).replace("\\", "/").lower()
            data = open(full, "rb").read()
            texs = find_textures(data)
            if not texs:
                continue
            total_tex += len(texs)
            by_ext[ext] = by_ext.get(ext, 0) + len(texs)
            for tx in texs:
                fmt_counts[tx["format"]] = fmt_counts.get(tx["format"], 0) + 1
            if rel in mod_containers or ext in (".bmd", ".bop"):
                mod_container_tex[rel] = len(texs)

    print(f"\nScanned all unpacked .e/.bmd/.bop in {time.time()-t0:.2f}s:")
    print(f"  Total textures found: {total_tex}")
    print(f"  By ext: {by_ext}")
    print(f"  By format: {fmt_counts}")
    print(f"  Mod-touched & .bmd/.bop containers ({len(mod_container_tex)}):")
    for k in sorted(mod_container_tex):
        tag = " [MOD]" if k in mod_containers else ""
        print(f"    {k:40s} : {mod_container_tex[k]:4d} textures{tag}")
    missing_mod_c = sorted(c for c in mod_containers if c not in mod_container_tex)
    print(f"  Mod containers NOT in JP unpacked (or 0 tex): {missing_mod_c}")


if __name__ == "__main__":
    main()
