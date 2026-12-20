"""Quick visual dump of PS3 appkeep.bmd[229], btldata/btl_exit_text.tex[0..2], and PS3-only e0005/e4102 text banners."""
import json
import os
import sys

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from ps3_stage4_texture_pipeline import PS3_INV_JSON, OUT_DIR, find_ps3_textures, decode_ntx3_level0, read_ps3_entry

inv_map = {e["norm"]: e for e in json.load(open(PS3_INV_JSON, encoding="utf-8"))["entries"]}

targets = [
    ("appkeep.bmd", [229]),
    ("btldata/btl_exit_text.tex", [0, 1, 2]),
    ("cfdata/e4102.e", [0, 1]),
]
for c, idxs in targets:
    data = read_ps3_entry(inv_map, c)
    texs = find_ps3_textures(data)
    for ti in idxs:
        if ti < len(texs):
            tx = texs[ti]
            im = decode_ntx3_level0(data, tx)
            if im:
                safe = c.replace("/", "_")
                op = os.path.join(OUT_DIR, f"extra_{safe}_idx{ti}.png")
                im.save(op)
                print(f"Saved {op} ({tx['width']}x{tx['height']} {tx['format']})")
