import os, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont
sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from decode_fonts_verified import parse_font, decode_glyph

jp = parse_font(r"e:\Gemini\trustybell_analysis\work\jp_unpacked\p1.fnt")
m360_g = parse_font(r"d:\1.39更新包\mods\trustybell_zhcn\assets\p1_g.fnt")
jp_set = set(jp["mbc_codes"])
added_360 = [c for c in m360_g["mbc_codes"] if c not in jp_set]

known = "跳踏踢踩踪蹈塌蹦蹩蹭蹲躁身躯躲躺"

def norm_vec(arr, out_sz=32):
    ys, xs = np.where(arr > 0.15)
    if len(xs) == 0:
        return np.zeros(out_sz * out_sz, dtype=np.float32)
    sub = arr[ys.min():ys.max()+1, xs.min():xs.max()+1]
    sh, sw = sub.shape
    sc = min((out_sz - 4.0) / max(sh, 1), (out_sz - 4.0) / max(sw, 1))
    nw, nh = max(1, round(sw * sc)), max(1, round(sh * sc))
    pil = Image.fromarray((sub * 255).astype(np.uint8)).resize((nw, nh), Image.BILINEAR)
    c = np.zeros((out_sz, out_sz), dtype=np.float32)
    oy, ox = (out_sz - nh) // 2, (out_sz - nw) // 2
    c[oy:oy+nh, ox:ox+nw] = np.asarray(pil, dtype=np.float32) / 255.0
    v = c.ravel()
    n = np.linalg.norm(v)
    return v / n if n > 1e-6 else v

targets = []
for i, ch in enumerate(known):
    g, _ = decode_glyph(m360_g["data"], m360_g["mbc_glyphs"][added_360[i]])
    targets.append((ch, norm_vec(np.asarray(g, dtype=np.float32) / 255.0)))

specs = [
    (r"C:\Windows\Fonts\NotoSansSC-VF.ttf", "Regular"),
    (r"C:\Windows\Fonts\NotoSansSC-VF.ttf", "Medium"),
    (r"C:\Windows\Fonts\NotoSansSC-VF.ttf", "SemiBold"),
    (r"C:\Windows\Fonts\NotoSansSC-VF.ttf", "Bold"),
    (r"C:\Windows\Fonts\msyh.ttc", None),
    (r"C:\Windows\Fonts\msyhbd.ttc", None),
    (r"C:\Windows\Fonts\Dengb.ttf", None),
    (r"C:\Windows\Fonts\HYZhongHeiTi-197.ttf", None),
    (r"C:\Windows\Fonts\SIMYOU.TTF", None),
    (r"C:\Windows\Fonts\simhei.ttf", None),
]
for fp, var in specs:
    if not os.path.exists(fp):
        continue
    fnt = ImageFont.truetype(fp, 44)
    if var:
        try:
            fnt.set_variation_by_name(var)
        except Exception as e:
            print(fp, var, e)
            continue
    scores = []
    for ch, tv in targets:
        im = Image.new("L", (64, 64), 0)
        ImageDraw.Draw(im).text((8, 8), ch, fill=255, font=fnt)
        rv = norm_vec(np.asarray(im, dtype=np.float32) / 255.0)
        scores.append(float(np.dot(tv, rv)))
    print(f"{os.path.basename(fp):26s} {str(var):10s} mean={np.mean(scores):.4f} min={np.min(scores):.4f} max={np.max(scores):.4f}")
