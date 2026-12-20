import os, sys, glob
from PIL import Image
sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from decode_fonts_verified import parse_font, decode_glyph

OUT = r"e:\Gemini\trustybell_analysis\work\font_decode"
jp = parse_font(r"e:\Gemini\trustybell_analysis\work\jp_unpacked\p1.fnt")
m360 = parse_font(r"d:\1.39更新包\mods\trustybell_zhcn\assets\p1.fnt")
m360_g = parse_font(r"d:\1.39更新包\mods\trustybell_zhcn\assets\p1_g.fnt")
mps3 = parse_font(r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\p1.fnt")
mps3_g = parse_font(r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\p1_g.fnt")

jp_set = set(jp["mbc_codes"])
added_360 = [c for c in m360["mbc_codes"] if c not in jp_set]
added_ps3_only = [c for c in mps3["mbc_codes"] if c not in set(m360["mbc_codes"])]

print(f"added_360={len(added_360)}, added_ps3_only={len(added_ps3_only)}")
print("added_360 first 20:", [hex(c) for c in added_360[:20]])
print("added_360 last 20:", [hex(c) for c in added_360[-20:]])
print("added_ps3_only all 87:", [hex(c) for c in added_ps3_only])

def save_grid(pf, codes, path, cols=16):
    rows = (len(codes) + cols - 1) // cols
    img = Image.new("L", (cols * 48, rows * 48), 20)
    for idx, c in enumerate(codes):
        g, _ = decode_glyph(pf["data"], pf["mbc_glyphs"][c])
        img.paste(g, ((idx % cols) * 48, (idx // cols) * 48))
    img.save(path)
    print("Saved", path, img.size)

save_grid(m360, added_360[:128], os.path.join(OUT, "added360_p1_head.png"))
save_grid(m360_g, added_360[:128], os.path.join(OUT, "added360_p1g_head.png"))
save_grid(m360, added_360[-128:], os.path.join(OUT, "added360_p1_tail.png"))
save_grid(mps3, added_ps3_only, os.path.join(OUT, "addedps3_only_p1.png"))
save_grid(mps3_g, added_ps3_only, os.path.join(OUT, "addedps3_only_p1g.png"))

# List Chinese-capable TTF/OTF/TTC fonts in Windows\Fonts and E:\Gemini
print("\n=== C:\\Windows\\Fonts (CJK candidates) ===")
for f in sorted(os.listdir(r"C:\Windows\Fonts")):
    fl = f.lower()
    if any(k in fl for k in ["sim", "msyh", "deng", "kai", "fang", "song", "hei", "noto", "source", "han", "wen", "lxgw", "sarasa", "yu", "meiryo", "ming", "msj", "st"]):
        print(" ", f)
