"""Audit exact character inventory of the completed new proofread corpus (16,744 final records)
against original JP fonts (p1.fnt / p1_g.fnt) and 1.39 PS3 mod fonts (2,703 stylized Chinese glyphs).
Also render visual contact sheets of BC (single-byte ASCII/symbols) and fullwidth punct/letters in JP p1 & p1_g!
"""
import json
import os
import re
import sys
from collections import Counter
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from decode_fonts_verified import parse_font, decode_glyph

EDIT_ROOT = r"E:\Gemini\trustybell_translation_pack_edit"
PROOFREAD_JSON = os.path.join(EDIT_ROOT, "exported_human_proofread.json")
JP_JSONL = os.path.join(EDIT_ROOT, "text", "trustybell_zh_jp_proofread_full.jsonl")
CHARMAP_2703 = r"e:\Gemini\trustybell_analysis\work\charmap\charmap_final.json"
OUT_WORK = r"e:\Gemini\trustybell_analysis\work\new_font_audit"
os.makedirs(OUT_WORK, exist_ok=True)

TAG_RE = re.compile(r"<[^>]+>|\\n")


def main():
    # 1. Load proofread entries and JP baseline
    pr_raw = json.load(open(PROOFREAD_JSON, encoding="utf-8"))
    pr_entries = pr_raw.get("entries", pr_raw)
    pr_map = {e["stable_id"]: e["new_proofread"] for e in pr_entries}

    jp_rows = [json.loads(ln) for ln in open(JP_JSONL, encoding="utf-8")]
    print(f"JP targets: {len(jp_rows)}, exported proofread entries: {len(pr_map)}")

    # 2. Build final text per record (new_proofread if filled else JP fallback)
    new_only_chars = Counter()
    fallback_jp_chars = Counter()
    all_final_chars = Counter()
    new_only_visible = Counter()
    unfilled_by_class = Counter()

    for r in jp_rows:
        sid = r["stable_id"]
        if sid in pr_map and pr_map[sid]:
            txt = pr_map[sid]
            vis = TAG_RE.sub("", txt)
            for ch in txt:
                all_final_chars[ch] += 1
            for ch in vis:
                new_only_chars[ch] += 1
                new_only_visible[ch] += 1
        else:
            txt = r["jp"]
            unfilled_by_class[r["jp_slot_class"]] += 1
            vis = TAG_RE.sub("", txt)
            for ch in txt:
                all_final_chars[ch] += 1
            for ch in vis:
                fallback_jp_chars[ch] += 1

    print("Unfilled (retained JP) by class:", dict(unfilled_by_class))

    # 3. Categorize visible characters across new_proofread + fallback JP!
    def categorize(counter):
        cats = {
            "ascii_letters": set(),
            "ascii_digits": set(),
            "ascii_punct_space": set(),
            "fullwidth_latin_digits": set(),
            "fullwidth_punct_symbols": set(),
            "kana": set(),
            "hanzi_cjk": set(),
            "other_unicode": set(),
        }
        for ch in counter:
            cp = ord(ch)
            if cp < 128:
                if ch.isalpha():
                    cats["ascii_letters"].add(ch)
                elif ch.isdigit():
                    cats["ascii_digits"].add(ch)
                else:
                    cats["ascii_punct_space"].add(ch)
            elif 0xFF10 <= cp <= 0xFF19 or 0xFF21 <= cp <= 0xFF3A or 0xFF41 <= cp <= 0xFF5A:
                cats["fullwidth_latin_digits"].add(ch)
            elif 0x3040 <= cp <= 0x30FF:
                cats["kana"].add(ch)
            elif 0x4E00 <= cp <= 0x9FFF:
                cats["hanzi_cjk"].add(ch)
            elif (0x2000 <= cp <= 0x27FF) or (0x3000 <= cp <= 0x303F) or (0xFF00 <= cp <= 0xFFEF) or cp in (0x00B7, 0x00D7, 0x00F7, 0x00B0, 0x00A7, 0x00B1, 0x00A9, 0x00AE):
                cats["fullwidth_punct_symbols"].add(ch)
            else:
                cats["other_unicode"].add(ch)
        return cats

    cats_new = categorize(new_only_visible)
    cats_all = categorize(new_only_visible + fallback_jp_chars)

    print("\n=== VISIBLE CHAR BREAKDOWN (NEW PROOFREAD ONLY) ===")
    for k, s in cats_new.items():
        sample = "".join(sorted(s)[:40])
        print(f"  {k:26s}: {len(s):4d}  sample={sample!r}")

    print("\n=== VISIBLE CHAR BREAKDOWN (ALL 16,744 FINAL: NEW + JP FALLBACK) ===")
    for k, s in cats_all.items():
        sample = "".join(sorted(s)[:40])
        print(f"  {k:26s}: {len(s):4d}  sample={sample!r}")

    # 4. Compare against existing stylized glyphs in modps3_p1 (2,703) + jp_p1 (3,580)!
    cm_2703 = json.load(open(CHARMAP_2703, encoding="utf-8"))
    mod_zh_chars = set(cm_2703.values())
    jp_p1 = parse_font(r"e:\Gemini\trustybell_analysis\work\jp_unpacked\p1.fnt")
    jp_p1g = parse_font(r"e:\Gemini\trustybell_analysis\work\jp_unpacked\p1_g.fnt")
    jp_cp932_chars = set()
    for code in jp_p1["mbc_codes"]:
        try:
            jp_cp932_chars.add(bytes([code >> 8, code & 0xFF]).decode("cp932"))
        except Exception:
            pass

    new_non_ascii = {c for c in new_only_visible if ord(c) > 127}
    all_non_ascii = {c for c in (new_only_visible + fallback_jp_chars) if ord(c) > 127}

    in_mod = new_non_ascii & mod_zh_chars
    in_jp_only = (new_non_ascii - mod_zh_chars) & jp_cp932_chars
    missing_from_mod_and_jp = sorted(new_non_ascii - mod_zh_chars - jp_cp932_chars)
    missing_from_mod_hanzi = sorted(cats_new["hanzi_cjk"] - mod_zh_chars)

    print("\n=== COVERAGE VS EXISTING STYLIZED GLYPHS ===")
    print(f"  New proofread unique non-ASCII (>127): {len(new_non_ascii)}")
    print(f"    Already in 1.39 mod stylized Chinese glyphs (2,703): {len(in_mod)}")
    print(f"    In original JP p1.fnt (punct/kana/shared kanji):    {len(in_jp_only)}")
    print(f"    NOT in mod AND NOT in JP p1.fnt:                     {len(missing_from_mod_and_jp)} -> {''.join(missing_from_mod_and_jp)}")
    print(f"  New proofread Hanzi NOT in 1.39 mod stylized set:      {len(missing_from_mod_hanzi)} -> {''.join(missing_from_mod_hanzi)}")
    print(f"  ALL 16,744 final unique non-ASCII (>127):              {len(all_non_ascii)}")

    # 5. Inspect BC (single-byte) glyph table of JP p1.fnt and p1_g.fnt!
    print(f"\n=== JP p1.fnt BC codes ({len(jp_p1['bc_glyphs'])}) ===")
    bc_codes_p1 = sorted(jp_p1["bc_glyphs"].keys())
    print("  p1 BC range:", [hex(c) for c in bc_codes_p1[:25]], "...", [hex(c) for c in bc_codes_p1[-25:]])
    bc_codes_p1g = sorted(jp_p1g["bc_glyphs"].keys())
    print(f"=== JP p1_g.fnt BC codes ({len(jp_p1g['bc_glyphs'])}) ===")
    print("  p1_g BC range:", [hex(c) for c in bc_codes_p1g[:25]], "...", [hex(c) for c in bc_codes_p1g[-25:]])

    # Render BC sheets for p1 and p1_g so we can see EVERY ASCII letter/digit/symbol/icon!
    lbl = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 12)
    for name, pf in [("jp_p1_BC", jp_p1), ("jp_p1g_BC", jp_p1g)]:
        codes = sorted(pf["bc_glyphs"].keys())
        cols = 16
        rows = (len(codes) + cols - 1) // cols
        im = Image.new("RGB", (cols * 52, rows * 64), (24, 24, 30))
        dr = ImageDraw.Draw(im)
        for idx, c in enumerate(codes):
            gx, gy = (idx % cols) * 52, (idx // cols) * 64
            g, (x, y, w, h, _) = decode_glyph(pf["data"], pf["bc_glyphs"][c])
            im.paste(g.convert("RGB"), (gx + 2, gy + 14))
            ch_disp = chr(c) if 32 <= c < 127 else ""
            dr.text((gx + 2, gy + 1), f"{c:02X} {ch_disp}", fill=(255, 220, 100), font=lbl)
        sp = os.path.join(OUT_WORK, f"{name}_all.png")
        im.save(sp)
        print(f"  Saved {sp} ({im.size})")

    # Save audit JSON
    audit = {
        "jp_targets": len(jp_rows),
        "proofread_filled": len(pr_map),
        "unfilled_by_class": dict(unfilled_by_class),
        "new_proofread_counts": {k: len(v) for k, v in cats_new.items()},
        "all_final_counts": {k: len(v) for k, v in cats_all.items()},
        "new_non_ascii_total": len(new_non_ascii),
        "all_final_non_ascii_total": len(all_non_ascii),
        "new_hanzi_in_mod": len(cats_new["hanzi_cjk"] & mod_zh_chars),
        "new_hanzi_missing_from_mod": missing_from_mod_hanzi,
        "new_non_ascii_missing_from_mod_and_jp": missing_from_mod_and_jp,
        "new_fullwidth_punct_symbols": sorted(cats_new["fullwidth_punct_symbols"]),
        "new_fullwidth_latin_digits": sorted(cats_new["fullwidth_latin_digits"]),
        "new_other_unicode": sorted(cats_new["other_unicode"]),
    }
    out_j = os.path.join(OUT_WORK, "new_corpus_charset_audit.json")
    with open(out_j, "w", encoding="utf-8") as f:
        json.dump(audit, f, ensure_ascii=False, indent=2)
    print(f"Saved {out_j}")


if __name__ == "__main__":
    main()
