import json, struct, sys
sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from inventory_textures import find_textures

m = json.load(open(r"e:\Gemini\trustybell_analysis\output\images\matched_pairs_manifest.json", encoding="utf-8"))
for e in m["game_body"]:
    if e["format"] not in ("DXT1", "DXT3", "DXT5"):
        data = open(rf"e:\Gemini\trustybell_analysis\work\jp_unpacked\{e['container']}", "rb").read()
        ref = find_textures(data)[e["index"]]
        extra = ""
        if ref["kind"] == "NTEX":
            dds = data[ref["offset"]+8 : ref["offset"]+8+128]
            pf_flags = struct.unpack_from("<I", dds, 80)[0]
            fourcc = dds[84:88]
            rgb_bits, rm, gm, bm, am = struct.unpack_from("<IIIII", dds, 88)
            extra = f"DDS pf={pf_flags:#x} fourcc={fourcc!r} bits={rgb_bits} masks=({rm:#x},{gm:#x},{bm:#x},{am:#x})"
        print(f"  {e['container']}#{e['index']} {ref['kind']} {e['width']}x{e['height']} tiled={e['tiled']} end={e['endianness']} pix={ref['pix_size']} {extra}")
