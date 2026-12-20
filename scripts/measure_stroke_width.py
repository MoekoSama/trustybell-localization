"""Measure EXACT stroke thickness (ink pixels per skeleton/perimeter ratio + ink density + level-3 pixel fraction)
comparing existing JP/1.39 Mod hand-drawn glyphs vs newly redrawn 190 glyphs in BOTH p1.fnt and p1_g.fnt!
"""
import json
import sys
import numpy as np

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from decode_fonts_verified import parse_font, decode_glyph

P1_PATH = r"e:\Gemini\trustybell_analysis\output\font_rebuild\p1.fnt"
PG_PATH = r"e:\Gemini\trustybell_analysis\output\font_rebuild\p1_g.fnt"
CHARMAP_NEW = r"e:\Gemini\trustybell_analysis\output\font_rebuild\new_charmap.json"
BATCHES_META = r"e:\Gemini\trustybell_analysis\work\handdrawn_synth\missing_192_batches.json"


def measure_stroke_width(pf, codes):
    """Estimate exact stroke width = 2 * Area / Perimeter on 48x48 binary ink (level >= 2), plus ink density & level-3 share."""
    widths, densities, l3_shares = [], [], []
    d = pf["data"]
    for c in codes:
        if c not in pf["mbc_glyphs"]:
            continue
        g, (x, y, w, h, _) = decode_glyph(d, pf["mbc_glyphs"][c])
        arr = np.asarray(g, dtype=np.uint8)
        ink = arr >= 128  # levels 2 and 3
        area = float(ink.sum())
        if area < 10:
            continue
        # Count boundary transitions (4-neighbor perimeter)
        p = np.pad(ink, 1, mode="constant", constant_values=False)
        edges = (
            (ink & ~p[:-2, 1:-1]).sum()
            + (ink & ~p[2:, 1:-1]).sum()
            + (ink & ~p[1:-1, :-2]).sum()
            + (ink & ~p[1:-1, 2:]).sum()
        )
        # For a stroke of thickness T and length L: Area ~ T*L, Perimeter ~ 2*L -> T ~ 2*Area / Perimeter
        sw = 2.0 * area / max(1.0, float(edges))
        widths.append(sw)
        densities.append(float((arr / 255.0).sum()) / max(1, w * h))
        l3_shares.append(float((arr == 255).sum()) / max(1.0, float((arr > 0).sum())))
    return {
        "n": len(widths),
        "avg_stroke_px": round(float(np.mean(widths)), 3),
        "median_stroke_px": round(float(np.median(widths)), 3),
        "avg_ink_density": round(float(np.mean(densities)), 4),
        "level3_white_share": round(float(np.mean(l3_shares)), 3),
    }


def main():
    cm = json.load(open(CHARMAP_NEW, encoding="utf-8"))
    ch2code = {e["char"]: int(h, 16) for h, e in cm["code_to_entry"].items() if e["char"]}
    meta = json.load(open(BATCHES_META, encoding="utf-8"))
    nb_chars = [ch for ch in "".join(meta["batches"]) if ch in ch2code]
    nb_codes = [ch2code[ch] for ch in nb_chars]
    ref_codes = [c for ch, c in ch2code.items() if 0x4E00 <= ord(ch) <= 0x9FFF and ch not in set(nb_chars)][:400]

    for lbl, path in [("p1.fnt", P1_PATH), ("p1_g.fnt", PG_PATH)]:
        pf = parse_font(path)
        print(f"\n[{lbl}]")
        print("  Existing hand-drawn (ref 400):", measure_stroke_width(pf, ref_codes))
        print("  Redrawn 190 glyphs           :", measure_stroke_width(pf, nb_codes))


if __name__ == "__main__":
    main()
