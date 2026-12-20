"""PS3 Build Stage 01: Full Pre-Build Audit
1. Merge all user-returned PS3 translations (exact + fuzzy + priority, read-only!).
2. Audit exact missing glyph charset vs existing 3,444-slot hand-drawn new_charmap.json.
3. Audit ALL 800 PS3 BTX blocks (777 .e + 23 EBOOT.elf) for exact sequential (no-dedup) byte capacity!
4. Audit EBOOT.elf non-BTX item/character/shop tables + status & save/load UI layout tables (for zero screen clipping!).
5. Verify ALL PS3 texture replacement targets (7 PS3 priority PNGs + 66 Xbox 360 PNGs) against live PS3 containers!
"""
import json
import os
import re
import struct
import sys
from collections import Counter, defaultdict
from PIL import Image

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from btx_strict import scan_btx_strict
from build_charmap_and_audit_text import encode_text_to_bytes
from decode_fonts_verified import parse_font
from ps3_stage4_texture_pipeline import PS3_ARCHIVES, PS3_INV_JSON, find_ps3_textures, read_ps3_entry
from ps3_stage4b_full_image_and_roundtrip import predict_ntx3_pix_size

PS3_TRANS_DIR = r"e:\Gemini\trustybell_analysis\output\PS3_translation"
ELF_PATH = r"e:\Gemini\trustybell_analysis\work\ps3_audit\EBOOT.elf"
CHARMAP_JSON = r"e:\Gemini\trustybell_analysis\output\font_rebuild\new_charmap.json"
FONT_P1 = r"e:\Gemini\trustybell_analysis\output\font_rebuild\p1.fnt"
PS3_P1 = r"e:\Gemini\trustybell_analysis\work\ps3_audit\ps3_p1.fnt"
PS3_P1G = r"e:\Gemini\trustybell_analysis\work\ps3_audit\ps3_p1_g.fnt"
PS3_CN_DIR = r"E:\Codex\dot\TrustyBell_PS3_priority_中文成品"
X360_CN_DIR = r"E:\Codex\dot\TrustyBell_game_body_jp_中文成品"
IMG_66_MANIFEST = r"e:\Gemini\trustybell_analysis\output\porting_audit\finished_66_images_writeback_manifest.json"
OUT_JSON = r"e:\Gemini\trustybell_analysis\work\ps3_build\audit_01_full.json"

os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)


def parse_sid(sid: str):
    fn, rest = sid.split("#text:")
    b, _, rid = rest.split("/")
    return fn.lower(), int(b), int(rid)


def main():
    # 1. Load ALL PS3 translations cleanly (read-only)
    merged = {}  # (file, blob, id) -> {"stable_id", "jp", "zh", "src"}
    src_counts = Counter()
    for name in ("exact.json", "fuzzy.json", "priority.json", "retranslate.json", "other.json"):
        p = os.path.join(PS3_TRANS_DIR, name)
        rows = json.load(open(p, encoding="utf-8"))
        for r in rows:
            sid = r["stable_id"]
            k = parse_sid(sid)
            zh = r.get("zh", "")
            # Never overwrite a filled entry with an empty template entry!
            if k not in merged or (not merged[k]["zh"] and zh):
                merged[k] = {"stable_id": sid, "jp": r.get("jp", ""), "zh": zh, "src": name}
            if zh and merged[k]["src"] == name:
                src_counts[name] += 1

    filled = {k: v for k, v in merged.items() if v["zh"]}
    print(f"=== 1. PS3 TRANSLATION MERGE ===")
    print(f"Total unique BTX locations: {len(merged)} | Filled: {len(filled)} | Empty (keep JP): {len(merged) - len(filled)}")
    print(f"Filled by source file: {dict(src_counts)}")

    # Check for any leftover Xbox button references in non-debug gameplay lines
    xbox_btn_re = re.compile(r"【[ABXY]键】|[ABXY]按钮|LT键|RT键|LB键|RB键|Ａボタン|Ｂボタン|Ｘボタン|Ｙボタン|ＬＢボタン|ＲＢボタン|ＬＴボタン|ＲＴボタン")
    xbox_btn_hits = []
    for k, v in filled.items():
        if k[0] == "cfdata/zzz01.e":
            continue
        if xbox_btn_re.search(v["zh"]):
            xbox_btn_hits.append({"sid": v["stable_id"], "jp": v["jp"][:60], "zh": v["zh"][:60]})
    print(f"Leftover Xbox button refs in gameplay filled rows: {len(xbox_btn_hits)}")
    for h in xbox_btn_hits[:10]:
        print(f"  [XBOX BTN] {h['sid']}: {h['zh']}  (JP: {h['jp']})")

    # 2. Charset audit against existing 3,444-slot hand-drawn charmap + BC half-width!
    cm = json.load(open(CHARMAP_JSON, encoding="utf-8"))
    ch2code = {v["char"]: int(k, 16) for k, v in cm["code_to_entry"].items()}
    pf_p1 = parse_font(FONT_P1)
    bc_codes = set(pf_p1["bc_glyphs"].keys())
    # Also include 12 character names + Reprise title + shops
    extra_texts = [
        "阿雷格雷托", "波尔卡", "比特", "肖邦", "薇奥拉", "萨尔萨",
        "吉尔巴", "法尔塞托", "克拉维斯", "玛奇", "克雷森多", "塞蕾娜德",
        "信赖铃音 ～肖邦之梦～\n再奏", "商店1", "生命", "还需", "经验值", "等级",
    ]
    missing_chars = Counter()
    missing_examples = {}
    ctrl_re = re.compile(r"<[^>]*>")

    def scan_text_chars(text: str, sid: str):
        t = text.replace("\\n", "\n")
        # Strip <...> tags? Wait: check how encode_text_to_bytes handles them!
        # Let's test char-by-char using exact encode_text_to_bytes rules:
        i = 0
        while i < len(t):
            ch = t[i]
            o = ord(ch)
            if o < 0x80:
                i += 1
                continue
            if ch in ch2code:
                i += 1
                continue
            # Check if half-width katakana in BC
            try:
                b = ch.encode("cp932")
                if len(b) == 1 and b[0] in bc_codes:
                    i += 1
                    continue
            except Exception:
                pass
            missing_chars[ch] += 1
            missing_examples.setdefault(ch, sid)
            i += 1

    for k, v in filled.items():
        scan_text_chars(v["zh"], v["stable_id"])
    for et in extra_texts:
        scan_text_chars(et, "EXTRA_EBOOT_TABLE")

    print(f"\n=== 2. CHARSET AUDIT (VS 3,444 HAND-DRAWN SLOTS) ===")
    print(f"Missing unique characters needed for PS3: {len(missing_chars)} (total instances: {sum(missing_chars.values())})")
    for ch, cnt in missing_chars.most_common(40):
        print(f"  U+{ord(ch):04X} '{ch}' x{cnt} (e.g. {missing_examples[ch]})")

    # Build temporary encoding map (mapping missing chars to dummy 2-byte code 0x889F) to compute EXACT BTX byte sizes!
    tmp_codes = dict(ch2code)
    for ch in missing_chars:
        tmp_codes[ch] = 0x889F

    # 3. EXHAUSTIVE 800-BTX CAPACITY AUDIT (ALL 777 .e + ALL 23 EBOOT.elf)!
    inv = json.load(open(PS3_INV_JSON, encoding="utf-8"))
    inv_map = {e["norm"]: e for e in inv["entries"]}
    elf = open(ELF_PATH, "rb").read()

    by_file = defaultdict(list)
    for (fn, bi, rid), v in filled.items():
        by_file[fn].append((bi, rid, v))

    total_blobs = 0
    fit_seq = 0
    fit_dedup = 0
    overflow_seq = []
    enc_errors = []

    all_files = sorted(set(by_file.keys()))
    for fn in all_files:
        data = elf if fn == "eboot.elf" else read_ps3_entry(inv_map, fn)
        btx_list, _ = scan_btx_strict(data)
        # Group filled entries by blob
        per_blob = defaultdict(dict)
        for bi, rid, v in by_file[fn]:
            per_blob[bi][rid] = v
        for bi, b in enumerate(btx_list):
            if bi not in per_blob:
                continue
            jp_blk = b["subblocks"].get("JPN ")
            if not jp_blk:
                continue
            total_blobs += 1
            cap = jp_blk["avail_pool_bytes"]
            seq_len = 0
            seen = set()
            dedup_len = 0
            row_deltas = []
            for rid, orig_b in jp_blk["entries"].items():
                if rid in per_blob[bi]:
                    zh = per_blob[bi][rid]["zh"]
                    try:
                        eb = encode_text_to_bytes(zh, tmp_codes)
                    except Exception as ex:
                        enc_errors.append({"sid": per_blob[bi][rid]["stable_id"], "err": str(ex), "zh": zh[:60]})
                        eb = orig_b
                    if len(eb) > len(orig_b):
                        row_deltas.append((len(eb) - len(orig_b), rid, len(orig_b), len(eb), zh[:40]))
                else:
                    eb = orig_b
                seq_len += len(eb) + 1
                if eb not in seen:
                    seen.add(eb)
                    dedup_len += len(eb) + 1
            if seq_len <= cap:
                fit_seq += 1
            else:
                other_lang_bytes = b["size"] - (jp_blk["sub_end"] - b["offset"])
                row_deltas.sort(reverse=True)
                overflow_seq.append({
                    "file": fn,
                    "blob": bi,
                    "offset_hex": hex(b["offset"]),
                    "btx_size": b["size"],
                    "nlangs": b["nlangs"],
                    "cap": cap,
                    "seq_len": seq_len,
                    "dedup_len": dedup_len,
                    "delta_seq": seq_len - cap,
                    "delta_dedup": dedup_len - cap,
                    "other_lang_bytes": other_lang_bytes,
                    "can_reclaim_lang_zero_delta": (b["nlangs"] > 1 and (seq_len - cap) < other_lang_bytes - 256),
                    "top_growers": row_deltas[:5],
                })
            if dedup_len <= cap:
                fit_dedup += 1

    overflow_seq.sort(key=lambda x: -x["delta_seq"])
    print(f"\n=== 3. EXHAUSTIVE BTX CAPACITY AUDIT (ALL {total_blobs} MODIFIED BLOBS) ===")
    print(f"Strict sequential (no-dedup) FIT Mode A: {fit_seq}/{total_blobs} | OVERFLOW: {len(overflow_seq)} | Dedup FIT: {fit_dedup}/{total_blobs} | Encode errors: {len(enc_errors)}")
    for ov in overflow_seq:
        print(f"  [OVERFLOW] {ov['file']}#{ov['blob']} (langs={ov['nlangs']}) cap={ov['cap']} seq={ov['seq_len']} (+{ov['delta_seq']} B) dedup={ov['dedup_len']} ({ov['delta_dedup']:+d} B) other_lang={ov['other_lang_bytes']} B reclaim_ok={ov['can_reclaim_lang_zero_delta']}")
        for g in ov["top_growers"][:2]:
            print(f"      grower #{g[1]}: +{g[0]} B ({g[2]}->{g[3]}) {g[4]}")
    if enc_errors:
        print("  ENCODE ERRORS:", enc_errors[:5])

    # 4. EBOOT.elf external item table check + menu/save/load spacing geometry search!
    #    On Xbox 360 v1.0.3, external item names like 'ハンティングナイフ' existed outside BTX! Check if PS3 has non-BTX copies of item names!
    btx_ranges = [(b["offset"], b["offset"] + b["size"]) for b in scan_btx_strict(elf)[0]]
    def in_btx(o):
        return any(s <= o < e for s, e in btx_ranges)
    print(f"\n=== 4. EBOOT.elf NON-BTX ITEM TABLE & SAVE/LOAD LAYOUT CHECK ===")
    for probe in ("ハンティングナイフ", "クローバー", "エンジェルハイロゥ", "サブイ様手帳", "ショップ１"):
        pat = probe.encode("cp932") + b"\x00"
        offs = []
        p = 0
        while True:
            i = elf.find(pat, p)
            if i < 0:
                break
            if not in_btx(i):
                offs.append(hex(i))
            p = i + 1
        print(f"  Non-BTX '{probe}': {offs[:5]}")

    # Check if PS3 EBOOT.elf has the 6 save/load combined-level layouts (Xbox 360 had X=240 moved to 216, hints moved left 16)
    # Search for big-endian 10-int rows referencing Blob 0 IDs for Lv.(55), Return(57), TIME(51), Golby(52)
    lv_rows = []
    pat_lv = struct.pack(">2i", 200, 55)
    p = 0
    while True:
        i = elf.find(pat_lv, p)
        if i < 0:
            break
        if i % 4 == 0 and i + 40 <= len(elf):
            r = struct.unpack_from(">10i", elf, i)
            if 0 <= r[2] <= 1280 and 0 <= r[3] <= 720 and 16 <= r[4] <= 800:
                lv_rows.append((hex(i), r))
        p = i + 4
    print(f"  Blob 0 Lv.(ID 55) UI layout rows: {len(lv_rows)}")
    for off_h, r in lv_rows:
        print(f"    @ {off_h}: {r}")

    # 5. VERIFY ALL PS3 TEXTURE TARGETS (7 PS3 priority + Xbox 360 55 e*.e + 3 e8070 + 12 camp_grp0..5 + title[13])!
    img66 = json.load(open(IMG_66_MANIFEST, encoding="utf-8"))["entries"]
    tex_plan = []
    # (A) 7 PS3 priority masters -> exact PS3 destinations
    ps3_master_map = [
        ("appkeep.bmd_0229.png", [("appkeep.bmd", 229)]),
        ("campdata_camp_grp0.bmd_0002.png", [(f"campdata/camp_grp{i}.bmd", 2) for i in range(6)]),
        ("cfdata_e2231.e_0038.png", [("cfdata/e1231.e", 0), ("cfdata/e2231.e", 38)]),
        ("cfdata_e4102.e_0001.png", [("cfdata/e4102.e", 1)]),
        ("cfdata_e4105_010.e_0000.png", [("cfdata/e4105_010.e", 0)]),
        ("cfdata_e9040.e_0001.png", [("cfdata/e9040.e", 1)]),
        ("title.bmd_0020.png", [("title.bmd", 20)]),
    ]
    for fname, dests in ps3_master_map:
        src = os.path.join(PS3_CN_DIR, fname)
        assert os.path.isfile(src), f"Missing PS3 finished PNG: {src}"
        for pc, ti in dests:
            tex_plan.append({"src": src, "ps3_container": pc, "ps3_idx": ti, "kind": "ps3_priority", "preserve_menu": False})

    # (B) Xbox 360 finished PNGs -> PS3 destinations!
    for e in img66:
        if not e["changed"]:
            continue
        src = os.path.join(X360_CN_DIR, e["png_rel"])
        c = e["container"]
        ti = e["tex_index"]
        if c == "cfdata/e8070.e":
            tex_plan.append({"src": src, "ps3_container": c, "ps3_idx": ti + 2, "kind": "x360_e8070_shifted", "preserve_menu": False})
        elif c.startswith("cfdata/"):
            tex_plan.append({"src": src, "ps3_container": c, "ps3_idx": ti, "kind": "x360_e_direct", "preserve_menu": False})
        elif e["png_rel"] == "appkeep.bmd/textures/311.png":
            for i in range(6):
                tex_plan.append({"src": src, "ps3_container": f"campdata/camp_grp{i}.bmd", "ps3_idx": 0, "kind": "x360_camp_grp_0", "preserve_menu": False})
        elif e["png_rel"] == "appkeep.bmd/textures/327.png":
            for i in range(6):
                tex_plan.append({"src": src, "ps3_container": f"campdata/camp_grp{i}.bmd", "ps3_idx": 1, "kind": "x360_camp_grp_1", "preserve_menu": False})
        elif e["png_rel"] == "title.bmd/textures/13.png":
            tex_plan.append({"src": src, "ps3_container": "title.bmd", "ps3_idx": 13, "kind": "x360_title13_preserve_lower", "preserve_menu": True})
        # Note: appkeep 228/229/305 (blank staff on PS3), 328 (superseded by camp_grp0_0002), 424 (superseded by appkeep_0229) are intentionally excluded!

    tex_ok = 0
    tex_bad = []
    cache_texs = {}
    for item in tex_plan:
        pc = item["ps3_container"]
        if pc not in cache_texs:
            cache_texs[pc] = find_ps3_textures(read_ps3_entry(inv_map, pc))
        texs = cache_texs[pc]
        ti = item["ps3_idx"]
        im = Image.open(item["src"])
        if ti >= len(texs):
            tex_bad.append({**item, "err": f"idx {ti} >= {len(texs)}"})
            continue
        tx = texs[ti]
        pred = predict_ntx3_pix_size(tx)
        if (tx["width"], tx["height"]) != im.size or pred != tx["pix_size"]:
            tex_bad.append({**item, "err": f"size {im.size} vs {(tx['width'], tx['height'])}, pred {pred} vs {tx['pix_size']}"})
            continue
        item["format"] = tx["format"]
        item["size"] = [tx["width"], tx["height"]]
        item["mips"] = tx["mips"]
        item["pitch"] = tx["pitch"]
        item["pix_size"] = tx["pix_size"]
        tex_ok += 1

    print(f"\n=== 5. PS3 TEXTURE REPLACEMENT PLAN VERIFICATION ===")
    print(f"Total PS3 texture writebacks: {len(tex_plan)} | VERIFIED PASS: {tex_ok} | FAIL: {len(tex_bad)}")
    if tex_bad:
        print("  TEXTURE FAILS:", tex_bad[:10])

    out = {
        "translation_summary": {
            "total_locations": len(merged),
            "filled": len(filled),
            "empty_keep_jp": len(merged) - len(filled),
            "filled_by_src": dict(src_counts),
            "xbox_btn_leftovers": xbox_btn_hits,
        },
        "charset": {
            "missing_unique": len(missing_chars),
            "missing_total_instances": sum(missing_chars.values()),
            "missing_chars": [{"char": ch, "codepoint": f"U+{ord(ch):04X}", "count": cnt, "example": missing_examples[ch]} for ch, cnt in missing_chars.most_common()],
        },
        "btx_capacity": {
            "total_modified_blobs": total_blobs,
            "fit_seq_mode_a": fit_seq,
            "fit_dedup": fit_dedup,
            "overflow_count": len(overflow_seq),
            "overflows": overflow_seq,
            "enc_errors": enc_errors,
        },
        "texture_plan": {
            "total": len(tex_plan),
            "verified_pass": tex_ok,
            "fails": tex_bad,
            "entries": tex_plan,
        },
    }
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f"Saved {OUT_JSON}")


if __name__ == "__main__":
    main()
