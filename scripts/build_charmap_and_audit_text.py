"""Build a clean, collision-free, CP932-preserving compact Shift-JIS charmap for the completed
new proofread corpus (15,073 new + 1,671 retained JP fallbacks = 16,744 JP targets), and run
exact 761-blob BTX writeback capacity auditing across default.xex (23 blobs) and all 545 .e files (738 blobs).
"""
import json
import os
import re
import sys
from collections import Counter

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from btx_strict import scan_btx_strict
from decode_fonts_verified import parse_font

JP_TEXT_JSON = r"e:\Gemini\trustybell_analysis\work\jp_text_all.json"
PROOFREAD_JSON = r"e:\Gemini\trustybell_analysis\output\porting_audit\release_proofread.json"
JP_P1_FNT = r"e:\Gemini\trustybell_analysis\work\jp_unpacked\p1.fnt"
UNPACKED_DIR = r"e:\Gemini\trustybell_analysis\work\jp_unpacked"
XEX_UNPACKED = r"e:\Gemini\trustybell_analysis\work\default_jp_unpacked.xex"

OUT_CHARMAP_DIR = r"e:\Gemini\trustybell_analysis\output\font_rebuild"
OUT_AUDIT_JSON = r"e:\Gemini\trustybell_analysis\output\porting_audit\new_text_btx_capacity_manifest.json"

TAG_RE = re.compile(r"<[^>]*>|\\n")


def valid_sjis_kanji_slots():
    """Generate all valid Shift-JIS 2-byte codes in safe JIS Kanji range 0x889F..0x9FFC and 0xE040..0xEAA4."""
    leads = list(range(0x88, 0xA0)) + list(range(0xE0, 0xEB))
    trails = list(range(0x40, 0x7F)) + list(range(0x80, 0xFD))
    for lb in leads:
        for tb in trails:
            code = (lb << 8) | tb
            if code < 0x889F:
                continue
            if code > 0xEAA4:
                break
            yield code


def decode_sjis_code(code: int):
    try:
        return bytes([(code >> 8) & 0xFF, code & 0xFF]).decode("cp932")
    except Exception:
        return None


def encode_cp932_2byte(ch: str):
    try:
        b = ch.encode("cp932")
        if len(b) == 2:
            return (b[0] << 8) | b[1]
    except Exception:
        pass
    return None


def extract_raw_2byte_codes(raw: bytes):
    """Extract all 2-byte Shift-JIS codes from raw BTX bytes."""
    codes = set()
    i = 0
    n = len(raw)
    while i < n:
        b = raw[i]
        if (0x81 <= b <= 0x9F) or (0xE0 <= b <= 0xFC):
            if i + 1 < n:
                codes.add((b << 8) | raw[i + 1])
                i += 2
                continue
        i += 1
    return codes


def encode_text_to_bytes(text: str, ch2code: dict) -> bytes:
    """Encode proofread Unicode string (with <...> tags and literal \\n) into Shift-JIS bytes."""
    out = bytearray()
    for ch in text:
        o = ord(ch)
        if o < 0x80:
            out.append(o)
        else:
            if ch not in ch2code:
                raise KeyError(f"Unmapped character U+{o:04X} ({ch!r}) in text: {text[:60]!r}")
            code = ch2code[ch]
            out.append((code >> 8) & 0xFF)
            out.append(code & 0xFF)
    return bytes(out)


def dedup_pool_bytes(entries: dict) -> int:
    uniq = set(entries.values())
    return sum(len(s) + 1 for s in uniq)


def main():
    jp_records = json.load(open(JP_TEXT_JSON, encoding="utf-8"))["records"]
    pr_raw = json.load(open(PROOFREAD_JSON, encoding="utf-8"))
    from release_checks import checked_text, external_strings, AUDIT, require, digest, PROOF, RELEASE, load
    review = load(AUDIT / "text_review.json")
    require(review["source_sha256"] == digest(PROOF.read_bytes()) and review["release_sha256"] == digest(RELEASE.read_bytes()), "Run audit_final_text.py first")
    pr_map = checked_text(jp_records, pr_raw["entries"])
    candidates = external_strings()
    (AUDIT / "external_strings.json").write_text(json.dumps(candidates, ensure_ascii=False, indent=2), encoding="utf8")
    print(f"Loaded JP records: {len(jp_records)}, proofread entries: {len(pr_map)}")

    jp_p1 = parse_font(JP_P1_FNT)
    jp_mbc_set = set(jp_p1["mbc_codes"])

    # Step 1: Collect all required non-ASCII chars from proofread text, and all raw 2-byte codes from retained JP fallbacks
    new_non_ascii = Counter()
    kana_in_new = []
    retained_jp_codes = Counter()
    retained_count = 0
    proofread_used = 0

    for rec in jp_records:
        k = (rec["file"].lower().replace("\\", "/"), int(rec["blob"]), int(rec["id"]))
        if k in pr_map and pr_map[k] != "":
            proofread_used += 1
            txt = pr_map[k]
            for ch in txt:
                if ord(ch) >= 0x80:
                    new_non_ascii[ch] += 1
                    if ch != "・" and 0x3040 <= ord(ch) <= 0x30FF and len(kana_in_new) < 20:
                        kana_in_new.append({"key": f"{k[0]}#{k[1]}/{k[2]}", "char": ch, "text": txt[:80]})
        else:
            retained_count += 1
            raw = bytes.fromhex(rec["jp_hex"])
            for c in extract_raw_2byte_codes(raw):
                retained_jp_codes[c] += 1

    print(f"Matched proofread={proofread_used}, retained_jp={retained_count}, unique_new_non_ascii={len(new_non_ascii)}, unique_retained_jp_2b_codes={len(retained_jp_codes)}")
    if kana_in_new:
        print(f"Kana occurrences in new proofread (sample): {kana_in_new[:10]}")

    # Step 2: Build collision-free CP932-preserving compact charmap
    # Reserve ALL original JP non-Kanji MBC codes (< 0x889F, i.e., symbols, fullwidth ASCII/digits, Kana, Roman numerals, box/UI icons)
    # AND ALL 2-byte codes actually used in retained JP fallback records!
    code2entry = {}  # int code -> {"char": str, "source": str, "category": str}
    ch2code = {}     # str char -> int code

    # 2a. Preserve ALL original JP non-Kanji MBC codes (< 0x889F) verbatim
    for c in sorted(jp_mbc_set):
        if c < 0x889F:
            ch = decode_sjis_code(c)
            code2entry[c] = {
                "code_hex": f"{c:04X}",
                "char": ch if ch is not None else "",
                "origin": "jp_non_kanji_preserved",
                "cp932_native": (ch is not None),
            }
            if ch is not None and ch not in ch2code:
                ch2code[ch] = c

    # 2b. Preserve ALL original JP 2-byte codes occurring in the 1,672 retained JP fallback records
    # Reserve original slots also used outside the BTX tables.
    for row in candidates:
        retained_jp_codes.update(extract_raw_2byte_codes(row["text"].encode("cp932")))
    for c in sorted(retained_jp_codes.keys()):
        if c not in code2entry:
            ch = decode_sjis_code(c)
            code2entry[c] = {
                "code_hex": f"{c:04X}",
                "char": ch if ch is not None else "",
                "origin": "jp_fallback_preserved",
                "cp932_native": (ch is not None),
            }
            if ch is not None and ch not in ch2code:
                ch2code[ch] = c

    # 2c. For every char in new_non_ascii:
    #     - If already mapped via 2a/2b, reuse!
    #     - Else if it has a native CP932 2-byte code in jp_mbc_set (or valid SJIS Kanji range) that is free, use its native CP932 code!
    #     - Else assign sequentially to free valid Shift-JIS Kanji slots (0x889F..0x9FFC -> 0xE040..0xEAA4)!
    unassigned_new = []
    native_reused = 0
    for ch in sorted(new_non_ascii.keys(), key=lambda x: ord(x)):
        if ch in ch2code:
            native_reused += 1
            continue
        native_c = encode_cp932_2byte(ch)
        if native_c is not None and native_c not in code2entry and ((0x8140 <= native_c <= 0x9FFC) or (0xE040 <= native_c <= 0xEAA4)):
            code2entry[native_c] = {
                "code_hex": f"{native_c:04X}",
                "char": ch,
                "origin": "new_native_cp932",
                "cp932_native": True,
            }
            ch2code[ch] = native_c
            native_reused += 1
        else:
            unassigned_new.append(ch)

    slot_gen = (c for c in valid_sjis_kanji_slots() if c not in code2entry)
    # Also ensure punctuation like U+00B7 '·' and U+2014 '—' get valid Shift-JIS slots cleanly
    for ch in unassigned_new:
        c = next(slot_gen)
        code2entry[c] = {
            "code_hex": f"{c:04X}",
            "char": ch,
            "origin": "new_custom_slot",
            "cp932_native": False,
        }
        ch2code[ch] = c

    # Sanity assertions
    assert len(set(ch2code.values())) == len(ch2code), "Duplicate codepoint in ch2code!"
    for ch in new_non_ascii:
        assert ch in ch2code, f"Missing char {ch!r}"
    for c in code2entry:
        lb, tb = (c >> 8) & 0xFF, c & 0xFF
        assert (0x81 <= lb <= 0x9F) or (0xE0 <= lb <= 0xEA), f"Lead byte out of safe range: {c:04X}"
        assert (0x40 <= tb <= 0x7E) or (0x80 <= tb <= 0xFC), f"Trail byte invalid: {c:04X}"

    # Step 3: Encode ALL 16,744 final records into exact final bytes!
    final_bytes = {}
    for rec in jp_records:
        k = (rec["file"].lower().replace("\\", "/"), int(rec["blob"]), int(rec["id"]))
        if k in pr_map and pr_map[k] != "":
            final_bytes[k] = encode_text_to_bytes(pr_map[k], ch2code)
        else:
            final_bytes[k] = bytes.fromhex(rec["jp_hex"])

    # Step 4: Audit ALL 761 JPN BTX sub-blocks (23 default.xex + 738 .e)
    targets = []
    for r, _, files in os.walk(UNPACKED_DIR):
        for fn in sorted(files):
            if fn.lower().endswith(".e"):
                full = os.path.join(r, fn)
                rel = os.path.relpath(full, UNPACKED_DIR).replace("\\", "/").lower()
                targets.append((rel, full))
    targets.sort()
    targets.append(("default.xex", XEX_UNPACKED))

    # Load interleaved .e set from image audit if present
    interleaved_e = set()
    img_manifest_path = r"e:\Gemini\trustybell_analysis\output\porting_audit\finished_66_images_writeback_manifest.json"
    if os.path.isfile(img_manifest_path):
        im = json.load(open(img_manifest_path, encoding="utf-8"))
        for ex in im.get("all_e_btx_vs_ntx2_ordering", {}).get("btx_before_ntx2_examples", []):
            interleaved_e.add(ex["file"])

    per_blob = []
    xex_over_modeA = []
    e_over_modeA = []
    xex_over_modeB = []
    e_over_modeB = []
    xex_ok_A = e_ok_A = 0
    xex_ok_B = e_ok_B = 0
    interleaved_over_A = []

    for rel, full in targets:
        data = open(full, "rb").read()
        blobs, _ = scan_btx_strict(data)
        is_xex = (rel == "default.xex")
        for b_idx, blob in enumerate(blobs):
            if "JPN " not in blob["subblocks"]:
                continue
            sb = blob["subblocks"]["JPN "]
            jp_entries = sb["entries"]
            avail_A = sb["avail_pool_bytes"]
            # Mode B: reclaim unused sibling Western language sub-blocks inside the SAME BTX blob!
            # Keep every non-JPN sub-block as a valid 20-byte empty header (count=0, etab=0x14, nxt=0x14/0)
            # Wait: to be extra conservative, reserve 20 bytes + 8*count + 1 empty string byte if IDs must exist,
            # OR 20 bytes per empty sub-block (if game only accesses JPN). Let's calculate BOTH exact bounds!
            other_langs = [l for l in blob["lang_order"] if l != "JPN "]
            other_total_bytes = sum(blob["subblocks"][l]["sub_end"] - blob["subblocks"][l]["q"] for l in other_langs)
            # Conservative stub: keep full entry table (all IDs pointing to single shared "\x00" at +0x14 + 8*count)
            stub_keep_ids_bytes = sum(0x14 + 8 * blob["subblocks"][l]["count"] + 4 for l in other_langs)
            reclaim_keep_ids = max(0, other_total_bytes - stub_keep_ids_bytes)
            reclaim_empty_hdr = max(0, other_total_bytes - 0x14 * len(other_langs))
            avail_B_conservative = avail_A + reclaim_keep_ids
            avail_B_max = avail_A + reclaim_empty_hdr

            new_emap = {sid: final_bytes[(rel, b_idx, sid)] for sid in jp_entries}
            need = dedup_pool_bytes(new_emap)
            jp_dedup = dedup_pool_bytes(jp_entries)
            margin_A = avail_A - need
            margin_B_cons = avail_B_conservative - need
            margin_B_max = avail_B_max - need

            # Find top contributors if overflowing Mode A
            top_growth = []
            if margin_A < 0:
                diffs = []
                for sid in jp_entries:
                    dl = len(new_emap[sid]) - len(jp_entries[sid])
                    if dl > 0:
                        diffs.append((dl, sid, len(jp_entries[sid]), len(new_emap[sid]), pr_map.get((rel, b_idx, sid), "")[:60]))
                diffs.sort(reverse=True)
                top_growth = [{"id": d[1], "jp_bytes": d[2], "new_bytes": d[3], "delta": d[0], "sample": d[4]} for d in diffs[:5]]

            rec_out = {
                "file": rel,
                "changed": new_emap != jp_entries,
                "blob": b_idx,
                "btx_offset_hex": hex(blob["offset"]),
                "btx_total_bytes": blob["size"],
                "nlangs": blob["nlangs"],
                "entry_count": sb["count"],
                "jp_dedup_bytes": jp_dedup,
                "new_need_bytes": need,
                "modeA_avail_bytes": avail_A,
                "modeA_margin_bytes": margin_A,
                "modeA_fits": margin_A >= 0,
                "modeB_conservative_avail_bytes": avail_B_conservative,
                "modeB_conservative_margin_bytes": margin_B_cons,
                "modeB_conservative_fits": margin_B_cons >= 0,
                "modeB_max_avail_bytes": avail_B_max,
                "modeB_max_margin_bytes": margin_B_max,
                "modeB_max_fits": margin_B_max >= 0,
                "is_interleaved_ntx2_e": rel in interleaved_e,
                "top_growth_strings": top_growth,
            }
            per_blob.append(rec_out)

            if margin_A >= 0:
                if is_xex:
                    xex_ok_A += 1
                else:
                    e_ok_A += 1
            else:
                if is_xex:
                    xex_over_modeA.append(rec_out)
                else:
                    e_over_modeA.append(rec_out)
                    if rel in interleaved_e:
                        interleaved_over_A.append(rec_out)

            if margin_B_cons >= 0:
                if is_xex:
                    xex_ok_B += 1
                else:
                    e_ok_B += 1
            else:
                if is_xex:
                    xex_over_modeB.append(rec_out)
                else:
                    e_over_modeB.append(rec_out)

    xex_over_modeA.sort(key=lambda x: x["modeA_margin_bytes"])
    e_over_modeA.sort(key=lambda x: x["modeA_margin_bytes"])

    require(len(per_blob) == xex_ok_A + e_ok_A == 761, "Incomplete or overflowing BTX set")
    os.makedirs(OUT_CHARMAP_DIR, exist_ok=True)
    cm_json_path = os.path.join(OUT_CHARMAP_DIR, "new_charmap.json")
    cm_tsv_path = os.path.join(OUT_CHARMAP_DIR, "new_charmap.tsv")
    with open(cm_json_path, "w", encoding="utf-8") as f:
        json.dump({
            "total_mbc_glyphs": len(code2entry),
            "jp_original_mbc_glyphs": len(jp_mbc_set),
            "delta_vs_jp_glyphs": len(code2entry) - len(jp_mbc_set),
            "counts_by_origin": dict(Counter(v["origin"] for v in code2entry.values())),
            "code_min_hex": f"{min(code2entry):04X}",
            "code_max_hex": f"{max(code2entry):04X}",
            "code_to_entry": {f"{c:04X}": code2entry[c] for c in sorted(code2entry)},
        }, f, ensure_ascii=False, indent=2)
    with open(cm_tsv_path, "w", encoding="utf-8") as f:
        f.write("code_hex\tunicode\tchar\torigin\tcp932_native\n")
        for c in sorted(code2entry):
            e = code2entry[c]
            ch = e["char"]
            uc = f"U+{ord(ch):04X}" if ch else ""
            f.write(f"{e['code_hex']}\t{uc}\t{ch}\t{e['origin']}\t{e['cp932_native']}\n")

    print(f"Built compact charmap: {len(code2entry)} MBC glyphs (vs JP original {len(jp_mbc_set)}, delta={len(code2entry)-len(jp_mbc_set):+d})")
    print(f"  Origins: {dict(Counter(v['origin'] for v in code2entry.values()))}")
    print(f"  Range: 0x{min(code2entry):04X} .. 0x{max(code2entry):04X}")

    report = {
        "jp_targets": len(jp_records),
        "proofread_used": proofread_used,
        "retained_jp_fallback": retained_count,
        "charmap_total_mbc_glyphs": len(code2entry),
        "kana_in_new_proofread": kana_in_new,
        "total_jpn_subblocks": len(per_blob),
        "modeA_strict_jpn_inplace": {
            "xex_ok": xex_ok_A,
            "xex_overflow_count": len(xex_over_modeA),
            "e_ok": e_ok_A,
            "e_overflow_count": len(e_over_modeA),
            "interleaved_ntx2_e_overflow_count": len(interleaved_over_A),
            "xex_total_overflow_bytes": sum(-x["modeA_margin_bytes"] for x in xex_over_modeA),
            "e_total_overflow_bytes": sum(-x["modeA_margin_bytes"] for x in e_over_modeA),
            "xex_overflows": xex_over_modeA,
            "e_overflows": e_over_modeA,
        },
        "modeB_same_blob_western_reclaim_keep_ids": {
            "xex_ok": xex_ok_B,
            "xex_overflow_count": len(xex_over_modeB),
            "e_ok": e_ok_B,
            "e_overflow_count": len(e_over_modeB),
            "xex_overflows": xex_over_modeB,
            "e_overflows": e_over_modeB,
        },
        "per_blob": per_blob,
    }
    os.makedirs(os.path.dirname(OUT_AUDIT_JSON), exist_ok=True)
    with open(OUT_AUDIT_JSON, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    print("\n================ BTX WRITEBACK CAPACITY AUDIT (NEW PROOFREAD TEXT) ================")
    print(f"Mode A (Strict JPN-only in-place, 0-byte delta):")
    print(f"  default.xex: {xex_ok_A}/23 PASS, {len(xex_over_modeA)} OVERFLOW (total +{sum(-x['modeA_margin_bytes'] for x in xex_over_modeA)} B)")
    for x in xex_over_modeA:
        print(f"    XEX blob #{x['blob']:2d}: avail={x['modeA_avail_bytes']} need={x['new_need_bytes']} OVER={-x['modeA_margin_bytes']:+d} B | ModeB_cons_margin={x['modeB_conservative_margin_bytes']:+d} B")
    print(f"  .e files   : {e_ok_A}/738 PASS, {len(e_over_modeA)} OVERFLOW (total +{sum(-x['modeA_margin_bytes'] for x in e_over_modeA)} B), interleaved-NTX2 overflows={len(interleaved_over_A)}")
    for x in e_over_modeA[:20]:
        tag = " [INTERLEAVED NTX2!]" if x["is_interleaved_ntx2_e"] else ""
        print(f"    {x['file']}#{x['blob']}: avail={x['modeA_avail_bytes']} need={x['new_need_bytes']} OVER={-x['modeA_margin_bytes']:+d} B | ModeB_cons_margin={x['modeB_conservative_margin_bytes']:+d} B{tag}")
    if len(e_over_modeA) > 20:
        print(f"    ... and {len(e_over_modeA) - 20} more .e overflows (see JSON)")
    print(f"\nMode B (Same-BTX-blob Western-subblock reclaim, keep all 7 sub-block headers & IDs, STILL 0-byte blob/file delta):")
    print(f"  default.xex: {xex_ok_B}/23 PASS, {len(xex_over_modeB)} OVERFLOW")
    print(f"  .e files   : {e_ok_B}/738 PASS, {len(e_over_modeB)} OVERFLOW")
    for x in xex_over_modeB + e_over_modeB:
        print(f"    ModeB OVERFLOW: {x['file']}#{x['blob']} cons_margin={x['modeB_conservative_margin_bytes']} max_margin={x['modeB_max_margin_bytes']}")
    print(f"Saved {OUT_AUDIT_JSON}")


if __name__ == "__main__":
    main()
