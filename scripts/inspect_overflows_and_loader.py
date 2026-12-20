"""Inspect:
1. Exact 68 .e Mode A overflow causes + 23 default.xex exact margins.
2. Exact occurrence(s) of 'ン' in new proofread text.
3. Exact bytes/immediates around p1.fnt / p1_g.fnt / AppKeep.bmd references in default_jp_unpacked.xex.
"""
import json
import struct

AUDIT_JSON = r"e:\Gemini\trustybell_analysis\output\porting_audit\new_text_btx_capacity_manifest.json"
PROOFREAD_JSON = r"e:\Gemini\trustybell_translation_pack_edit\exported_human_proofread.json"
XEX_UNPACKED = r"e:\Gemini\trustybell_analysis\work\default_jp_unpacked.xex"
XEX_ANALYSIS = r"e:\Gemini\trustybell_analysis\output\porting_audit\xex_btx_and_sections_analysis.json"


def main():
    au = json.load(open(AUDIT_JSON, encoding="utf-8"))
    print("=== 23 default.xex BTX margins (Mode A strict JPN-only) ===")
    xex_blobs = [b for b in au["per_blob"] if b["file"] == "default.xex"]
    for b in xex_blobs:
        print(f"  blob #{b['blob']:2d}: count={b['entry_count']:4d} jp_dedup={b['jp_dedup_bytes']:5d} new_need={b['new_need_bytes']:5d} avail={b['modeA_avail_bytes']:5d} margin={b['modeA_margin_bytes']:+6d} B | ModeB_cons={b['modeB_conservative_margin_bytes']:+7d} B")
    min_xex = min(xex_blobs, key=lambda x: x["modeA_margin_bytes"])
    print(f"  Tightest XEX blob: #{min_xex['blob']} margin={min_xex['modeA_margin_bytes']} B")

    print("\n=== 68 .e Mode A overflow summary ===")
    e_ov = au["modeA_strict_jpn_inplace"]["e_overflows"]
    from collections import Counter
    samples = Counter()
    interleaved = []
    for x in e_ov:
        if x["is_interleaved_ntx2_e"]:
            interleaved.append((x["file"], x["blob"], x["modeA_margin_bytes"], x["top_growth_strings"]))
        for tg in x["top_growth_strings"]:
            samples[(tg["jp_bytes"], tg["new_bytes"], tg["delta"], tg["sample"])] += 1
    print(f"  Total .e Mode A overflows: {len(e_ov)}")
    print("  Unique overflowing string patterns:")
    for (jb, nb, dl, s), cnt in samples.most_common(15):
        print(f"    count={cnt:3d} | jp={jb}B -> new={nb}B (+{dl}B) | {s!r}")
    print(f"  Interleaved NTX2 .e overflows ({len(interleaved)}):")
    for it in interleaved:
        print(f"    {it}")

    print("\n=== Check 'ン' occurrences in exported_human_proofread.json ===")
    pr = json.load(open(PROOFREAD_JSON, encoding="utf-8"))["entries"]
    for it in pr:
        if "ン" in it["new_proofread"]:
            print(f"  {it['stable_id']}: {it['new_proofread']!r}")

    print("\n=== Inspect font loader call sites in default_jp_unpacked.xex ===")
    xa = json.load(open(XEX_ANALYSIS, encoding="utf-8"))
    data = open(XEX_UNPACKED, "rb").read()
    text_sec = [s for s in xa["pe_sections"] if s["name"] == ".text"][0]
    va0, fo0 = text_sec["va"], text_sec["file_off"]
    for fname in ("p1.fnt", "p1_g.fnt"):
        for hit in xa["key_string_refs"][fname]:
            for ref in hit["ppc_text_refs"]:
                use_va = int(ref["use_va"], 16)
                print(f"\n  [{fname}] ref at {ref['use_va']} (reg r{ref['reg']}):")
                for d in range(-6, 14):
                    va = use_va + d * 4
                    fo = fo0 + (va - va0)
                    w = struct.unpack_from(">I", data, fo)[0]
                    op = w >> 26
                    mark = " <---" if d == 0 else ""
                    # Decode simple PPC branch / li / lis / addi
                    desc = f"op={op:2d}"
                    if op == 18:  # b / bl
                        li = w & 0x03FFFFFC
                        if li & 0x02000000:
                            li -= 0x04000000
                        lk = "bl" if (w & 1) else "b "
                        desc = f"{lk} 0x{(va + li) & 0xFFFFFFFF:08x}"
                    elif op == 14:  # addi / li
                        rD = (w >> 21) & 31
                        rA = (w >> 16) & 31
                        imm = w & 0xFFFF
                        simm = imm - 0x10000 if imm >= 0x8000 else imm
                        desc = f"li r{rD}, {simm} (0x{imm:x})" if rA == 0 else f"addi r{rD}, r{rA}, {simm}"
                    elif op == 15:  # lis / addis
                        rD = (w >> 21) & 31
                        rA = (w >> 16) & 31
                        imm = w & 0xFFFF
                        desc = f"lis r{rD}, 0x{imm:04x}" if rA == 0 else f"addis r{rD}, r{rA}, 0x{imm:04x}"
                    print(f"    0x{va:08x}: {w:08x}  {desc}{mark}")


if __name__ == "__main__":
    main()
