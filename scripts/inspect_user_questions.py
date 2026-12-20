"""Inspect:
1. Exact 4 overflow patterns across all 68 Mode A overflowing .e blobs (with original JP text and chunk file locations).
2. Complete Japanese-character audit across ALL 15,072 proofread entries (Hiragana, Katakana, halfwidth Kana, JP punct/kanji hints)
   + full context of cfdata/tnt43.e#1 around 'ン' + summary of the 1,672 unfilled JP fallback entries.
3. Side-by-side comparison of JP original p1.fnt / p1_g.fnt vs 1.39 Mod p1.fnt / p1_g.fnt on shared Kanji, punct, and ASCII.
"""
import json
import os
import re
import sys
from collections import Counter
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from decode_fonts_verified import parse_font, decode_glyph

JP_TEXT_JSON = r"e:\Gemini\trustybell_analysis\work\jp_text_all.json"
PROOFREAD_JSON = r"e:\Gemini\trustybell_translation_pack_edit\exported_human_proofread.json"
AUDIT_JSON = r"e:\Gemini\trustybell_analysis\output\porting_audit\new_text_btx_capacity_manifest.json"
CHUNKS_DIR = r"e:\Gemini\trustybell_translation_pack_edit\chunks"

TAG_RE = re.compile(r"<[^>]*>|\\n")


def main():
    jp_recs = json.load(open(JP_TEXT_JSON, encoding="utf-8"))["records"]
    jp_map = {(r["file"].lower().replace("\\", "/"), int(r["blob"]), int(r["id"])): r for r in jp_recs}

    pr_entries = json.load(open(PROOFREAD_JSON, encoding="utf-8"))["entries"]
    pr_map = {}
    for it in pr_entries:
        fpart, rest = it["stable_id"].split("#text:", 1)
        bpart, _lang, idpart = rest.split("/", 2)
        pr_map[(fpart.lower().replace("\\", "/"), int(bpart), int(idpart))] = it

    # 1. Detailed inspection of the 68 Mode A overflows
    au = json.load(open(AUDIT_JSON, encoding="utf-8"))
    e_ov = au["modeA_strict_jpn_inplace"]["e_overflows"]
    print(f"=== 1. MODE A OVERFLOWS ({len(e_ov)} blobs) ===")
    fmt09_keys = []
    other_patterns = Counter()
    all_overflow_entries = []
    for ov in e_ov:
        f, b = ov["file"], ov["blob"]
        if f == "cfdata/fmt09.e" and b == 0:
            print(f"\n[cfdata/fmt09.e#0] avail={ov['modeA_avail_bytes']} need={ov['new_need_bytes']} over={-ov['modeA_margin_bytes']} B:")
            for k, r in sorted(jp_map.items()):
                if k[0] == f and k[1] == b:
                    new_t = pr_map[k]["new_proofread"] if k in pr_map else "(UNFILLED)"
                    print(f"  id={k[2]} | jp({r['jp_bytes']}B)={r['jp_text']!r}")
                    print(f"         | new={new_t!r}")
        else:
            for tg in ov["top_growth_strings"]:
                k = (f, b, tg["id"])
                jp_t = jp_map[k]["jp_text"]
                new_t = pr_map[k]["new_proofread"]
                other_patterns[(jp_t, new_t, tg["jp_bytes"], tg["new_bytes"])] += 1
                all_overflow_entries.append((f, b, tg["id"], jp_t, new_t))
    print("\nNon-fmt09 overflow string patterns:")
    for (jp_t, new_t, jb, nb), cnt in other_patterns.most_common():
        print(f"  x{cnt:2d} | jp({jb}B)={jp_t!r} -> new({nb}B)={new_t!r}")

    # 2. Exhaustive Japanese character audit in ALL 15,072 proofread entries!
    print("\n=== 2. EXHAUSTIVE JAPANESE RESIDUE AUDIT (15,072 proofread entries) ===")
    kana_hits = []
    jp_punct_hits = Counter()
    jp_special_kanji = []  # e.g. 々, ヶ, 〆, 〇, ヽ, ヾ, ー
    for k, it in sorted(pr_map.items()):
        txt = it["new_proofread"]
        vis = TAG_RE.sub("", txt)
        bad_kana = [ch for ch in vis if (0x3040 <= ord(ch) <= 0x309F) or (0x30A0 <= ord(ch) <= 0x30FF and ch != "・") or (0xFF65 <= ord(ch) <= 0xFF9F)]
        if bad_kana:
            kana_hits.append((it["stable_id"], bad_kana, txt, jp_map[k]["jp_text"]))
        for ch in vis:
            if ch in ("・", "「", "」", "『", "』", "　", "ー", "々", "ヶ", "〆"):
                jp_punct_hits[ch] += 1
            if ch in ("ー", "々", "ヶ", "〆"):
                jp_special_kanji.append((it["stable_id"], ch, txt))

    print(f"Hiragana/Katakana hits (excl '・'): {len(kana_hits)}")
    for h in kana_hits:
        print(f"  {h[0]} chars={h[1]}")
        print(f"    JP : {h[3]!r}")
        print(f"    NEW: {h[2]!r}")
    print(f"Special JP chars (ー,々,ヶ,〆) hits: {len(jp_special_kanji)}")
    for h in jp_special_kanji[:20]:
        print(f"  {h}")
    print(f"Punctuation usage counts: {dict(jp_punct_hits)}")

    # Print full context of cfdata/tnt43.e#1 around id 23 (Shiritori!)
    print("\n--- Context of cfdata/tnt43.e#1 (ids 10..32) ---")
    for sid in range(10, 33):
        k = ("cfdata/tnt43.e", 1, sid)
        if k in jp_map:
            new_t = pr_map[k]["new_proofread"] if k in pr_map else "(UNFILLED)"
            print(f"  id={sid:2d} | JP : {jp_map[k]['jp_text']!r}")
            print(f"        | NEW: {new_t!r}")

    # 3. Inspect the 1,672 unfilled entries breakdown (specifically the 284 visible_jp_untranslated & 162 has_cn_ref & 125 ending_e8050)
    print("\n=== 3. UNFILLED ENTRIES SAMPLE (from 1,672 retained JP) ===")
    unfilled_with_kana = []
    for k, r in sorted(jp_map.items()):
        if k not in pr_map or pr_map[k]["new_proofread"] == "":
            vis = TAG_RE.sub("", r["jp_text"]).strip()
            if any((0x3040 <= ord(c) <= 0x30FF) or (0x4E00 <= ord(c) <= 0x9FFF) for c in vis):
                unfilled_with_kana.append((k, r["jp_text"]))
    by_file = Counter(k[0] for k, _ in unfilled_with_kana)
    print(f"Unfilled entries containing visible CJK/Kana: {len(unfilled_with_kana)} across {len(by_file)} files")
    print("Top 20 files with unfilled visible JP text:")
    for fn, cnt in by_file.most_common(20):
        sample = next(t for k, t in unfilled_with_kana if k[0] == fn)
        print(f"  {fn:36s}: {cnt:4d} | sample={sample[:70]!r}")

    # 4. Render side-by-side comparison of JP original p1.fnt vs 1.39 Mod p1.fnt on shared Kanji
    jp_p1 = parse_font(r"e:\Gemini\trustybell_analysis\work\jp_unpacked\p1.fnt")
    mod_p1 = parse_font(r"d:\1.39更新包\mods\trustybell_zhcn\assets\p1.fnt")
    jp_g = parse_font(r"e:\Gemini\trustybell_analysis\work\jp_unpacked\p1_g.fnt")
    mod_g = parse_font(r"d:\1.39更新包\mods\trustybell_zhcn\assets\p1_g.fnt")
    cm = json.load(open(r"e:\Gemini\trustybell_analysis\work\charmap\charmap_final.json", encoding="utf-8"))
    ch2mod = {v: int(k, 16) for k, v in cm.items()}

    # Pick 16 Kanji that exist in BOTH JP CP932 AND 1.39 Mod custom added slots!
    shared = []
    for ch in "信赖音肖邦梦战斗魔法光暗风火水土雨夜曲革命城森村":
        try:
            b = ch.encode("cp932")
            jp_c = (b[0] << 8) | b[1]
        except Exception:
            jp_c = None
        if jp_c and jp_c in jp_p1["mbc_glyphs"] and ch in ch2mod and ch2mod[ch] in mod_p1["mbc_glyphs"]:
            shared.append((ch, jp_c, ch2mod[ch]))
    print(f"\n=== 4. Shared Kanji (JP original vs 1.39 Mod custom) count={len(shared)} ===")
    lbl = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 16)
    img = Image.new("RGB", (len(shared) * 48 + 20, 4 * 76 + 20), (18, 20, 26))
    dr = ImageDraw.Draw(img)
    rows = [
        ("JP Original p1.fnt (hand-drawn storybook)", jp_p1, 1),
        ("1.39 Mod p1.fnt (custom Chinese slots)", mod_p1, 2),
        ("JP Original p1_g.fnt (hand-drawn rounded Gothic)", jp_g, 1),
        ("1.39 Mod p1_g.fnt (custom Chinese slots)", mod_g, 2),
    ]
    for r_idx, (title, pf, which) in enumerate(rows):
        y0 = 10 + r_idx * 76
        dr.text((10, y0), title, fill=(255, 220, 120), font=lbl)
        for i, (ch, jp_c, mod_c) in enumerate(shared):
            c = jp_c if which == 1 else mod_c
            g, _ = decode_glyph(pf["data"], pf["mbc_glyphs"][c])
            img.paste(g.convert("RGB"), (10 + i * 48, y0 + 22))
    out_cmp = r"e:\Gemini\trustybell_analysis\work\new_font_audit\jp_vs_mod_handdrawn_compare.png"
    img.save(out_cmp)
    print(f"Saved {out_cmp}")


if __name__ == "__main__":
    main()
