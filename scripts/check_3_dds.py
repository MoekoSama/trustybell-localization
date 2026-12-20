import sys, struct
sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from inventory_textures import find_textures

for rel, tidx in [("title.bmd", 22), ("cfdata/e0040.e", 41), ("cfdata/e2190.e", 27)]:
    data = open(rf"e:\Gemini\trustybell_analysis\work\jp_unpacked\{rel}", "rb").read()
    ref = find_textures(data)[tidx]
    print(f"=== {rel}#tex:{tidx} ===")
    print("  ref:", ref)
    if ref["kind"] == "NTEX":
        dds = data[ref["offset"]+8 : ref["offset"]+8+128]
        h, w, pitch, depth, mips = struct.unpack_from("<IIIII", dds, 12)
        pf_flags = struct.unpack_from("<I", dds, 80)[0]
        fourcc = dds[84:88]
        rgb_bits, rmask, gmask, bmask, amask = struct.unpack_from("<IIIII", dds, 88)
        print(f"  DDS: {w}x{h} pitch={pitch} mips={mips} pf_flags={pf_flags:#x} fourcc={fourcc!r} rgb_bits={rgb_bits} masks=({rmask:#x},{gmask:#x},{bmask:#x},{amask:#x})")
