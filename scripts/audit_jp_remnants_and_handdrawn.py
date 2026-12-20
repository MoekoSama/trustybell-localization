"""Audit:
1. Exact breakdown of ALL 976 unfilled entries containing CJK/Kana (especially default.xex 784 & non-debug .e files)
   so we know 100% whether ANY real gameplay body text still has Japanese remnants!
2. Check 1.39 update package README/manifests for how its hand-drawn p1.fnt / p1_g.fnt were made.
3. Exact overlap counts of our 2,887 Hanzi against JP original p1.fnt vs 1.39 Mod (360 + PS3) p1.fnt.
"""
import json
import os
import re
import sys
from collections import Counter

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from decode_fonts_verified import parse_font

JP_TEXT_JSON = r"e:\Gemini\trustybell_analysis\work\jp_text_all.json"
PROOFREAD_JSON = r"e:\Gemini\trustybell_translation_pack_edit\exported_human_proofread.json"
CHARMAP_139 = r"e:\Gemini\trustybell_analysis\work\charmap\charmap_final.json"
JP_P1 = r"e:\Gemini\trustybell_analysis\work\jp_unpacked\p1.fnt"
MOD360_P1 = r"d:\1.39更新包\mods\trustybell_zhcn\assets\p1.fnt"
MODPS3_P1 = r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\p1.fnt"
TAG_RE = re.compile(r"<[^>]*>|\\n")


def main():
    jp_recs = json.load(open(JP_TEXT_JSON, encoding="utf-8"))["records"]
    pr_entries = json.load(open(PROOFREAD_JSON, encoding="utf-8"))["entries"]
    pr_map = {}
    for it in pr_entries:
        fpart, rest = it["stable_id"].split("#text:", 1)
        bpart, _lang, idpart = rest.split("/", 2)
        pr_map[(fpart.lower().replace("\\", "/"), int(bpart), int(idpart))] = it["new_proofread"]

    # 1. Inspect ALL unfilled visible-JP entries!
    print("=== 1. UNFILLED VISIBLE-JP BREAKDOWN ===")
    xex_by_blob = Counter()
    xex_samples = {}
    other_e_unfilled = []
    for r in jp_recs:
        k = (r["file"].lower().replace("\\", "/"), int(r["blob"]), int(r["id"]))
        if k in pr_map and pr_map[k] != "":
            continue
        vis = TAG_RE.sub("", r["jp_text"]).strip()
        has_cjk_kana = any((0x3040 <= ord(c) <= 0x30FF) or (0x4E00 <= ord(c) <= 0x9FFF) for c in vis)
        if not has_cjk_kana:
            continue
        if k[0] == "default.xex":
            xex_by_blob[k[1]] += 1
            xex_samples.setdefault(k[1], []).append((k[2], r["jp_text"]))
        elif k[0] != "cfdata/zzz01.e":
            other_e_unfilled.append((k, r["jp_text"]))

    print("default.xex unfilled visible-JP by blob:")
    for b, cnt in sorted(xex_by_blob.items()):
        samps = [f"#{i}:{t[:40]}" for i, t in xex_samples[b][:5]]
        print(f"  default.xex#{b:2d}: {cnt:4d} entries | samples={samps}")

    print(f"\nNon-zzz01 .e unfilled visible-JP total: {len(other_e_unfilled)}")
    real_look = []
    debug_bracket = 0
    for k, txt in other_e_unfilled:
        vis = TAG_RE.sub("", txt).strip()
        if vis.startswith("[") or "※" in vis or "ダミー" in vis or "テスト" in vis or "仮" in vis or "発生]" in vis or "未使用" in vis:
            debug_bracket += 1
        else:
            real_look.append((k, txt))
    print(f"  Of which debug/bracket/dummy/note: {debug_bracket}, potentially real dialogue/UI: {len(real_look)}")
    for k, txt in real_look[:40]:
        print(f"    {k[0]}#{k[1]}/{k[2]}: {txt!r}")

    # 2. Check 1.39 update package text/md/json files
    print("\n=== 2. 1.39 UPDATE PACKAGE METADATA FILES ===")
    for root, _, files in os.walk(r"d:\1.39更新包"):
        for fn in sorted(files):
            if fn.lower().endswith((".md", ".txt", ".json", ".toml", ".ini")):
                p = os.path.join(root, fn)
                if os.path.getsize(p) < 50000:
                    print(f"  {p} ({os.path.getsize(p)} B)")

    # 3. Exact Hanzi overlap: JP original vs 1.39 Mod (360 + PS3)
    jp_p1 = parse_font(JP_P1)
    m360_p1 = parse_font(MOD360_P1)
    mps3_p1 = parse_font(MODPS3_P1)
    cm139 = json.load(open(CHARMAP_139, encoding="utf-8"))

    # Collect all unique Hanzi in our 15,072 new proofread strings
    new_hanzi = set()
    for txt in pr_map.values():
        for ch in TAG_RE.sub("", txt):
            if 0x4E00 <= ord(ch) <= 0x9FFF:
                new_hanzi.add(ch)

    jp_chars = set()
    for c in jp_p1["mbc_codes"]:
        try:
            ch = bytes([(c >> 8) & 0xFF, c & 0xFF]).decode("cp932")
            jp_chars.add(ch)
        except Exception:
            pass

    mod360_chars = set()
    modps3_chars = set()
    for hex_c, ch in cm139.items():
        c = int(hex_c, 16)
        if c in m360_p1["mbc_glyphs"]:
            mod360_chars.add(ch)
        if c in mps3_p1["mbc_glyphs"]:
            modps3_chars.add(ch)

    in_jp = new_hanzi & jp_chars
    in_mod360 = new_hanzi & mod360_chars
    in_modps3 = new_hanzi & modps3_chars
    in_either_mod = in_mod360 | in_modps3
    in_jp_or_mod = in_jp | in_either_mod
    truly_missing = sorted(new_hanzi - in_jp_or_mod)
    missing_from_jp_only = sorted(new_hanzi - in_jp)

    print("\n=== 3. HANZI COVERAGE BY EXISTING HAND-DRAWN GLYPH SETS ===")
    print(f"  Total unique Hanzi in 15,072 proofread text: {len(new_hanzi)}")
    print(f"  In JP Original p1.fnt (exact CP932 Kanji)  : {len(in_jp)} (missing from JP alone: {len(missing_from_jp_only)})")
    print(f"  In 1.39 Mod 360 custom glyphs              : {len(in_mod360)}")
    print(f"  In 1.39 Mod PS3 custom glyphs              : {len(in_modps3)}")
    print(f"  In JP Original U 1.39 Mod (360+PS3)        : {len(in_jp_or_mod)}")
    print(f"  TRULY MISSING from BOTH JP & 1.39 Mod      : {len(truly_missing)}")
    print(f"  Missing list ({len(truly_missing)}): {''.join(truly_missing)}")


if __name__ == "__main__":
    main()
