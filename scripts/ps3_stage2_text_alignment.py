"""Stage 2: Stream ALL 739 PS3 .e files directly from USRDIR/archives/*.files (read-only),
extract ALL PS3 JPN BTX strings, and run exact alignment against our verified Xbox 360 JP ZH-CN corpus!
Also inspects PS3 button tags (<ib>, <ibN>) and categorizes all 65 PS3-only .e files.
"""
import hashlib
import json
import os
import re
import sys
from collections import Counter, defaultdict

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from btx_strict import scan_btx_strict

PS3_ARCHIVES = r"D:\Trusty Bell - Chopin no Yume Reprise (Japan)\Trusty Bell - Chopin no Yume Reprise (Japan)\PS3_GAME\USRDIR\archives"
PS3_INV_JSON = r"e:\Gemini\trustybell_analysis\work\ps3_audit\ps3_archives_inventory.json"
JP360_TEXT_JSON = r"e:\Gemini\trustybell_analysis\work\jp_text_all.json"
RELEASE_PROOFREAD = r"e:\Gemini\trustybell_analysis\output\porting_audit\release_proofread.json"
EXT_REF_JSONL = r"e:\Gemini\trustybell_analysis\output\text\trustybell_external_only_ref.jsonl"
OUT_JSON = r"e:\Gemini\trustybell_analysis\work\ps3_audit\ps3_text_alignment_audit.json"
OUT_PS3_TEXT = r"e:\Gemini\trustybell_analysis\work\ps3_audit\ps3_e_text_all.json"

TAG_RE = re.compile(r"<[^>]*>|\\n")
IB_TAG_RE = re.compile(r"<ib\d*>")


def norm_visible(s: str) -> str:
    return TAG_RE.sub("", s).strip()


def has_jp_or_cjk(s: str) -> bool:
    return any((0x3040 <= ord(c) <= 0x30FF) or (0x4E00 <= ord(c) <= 0x9FFF) for c in s)


def main():
    inv = json.load(open(PS3_INV_JSON, encoding="utf-8"))
    e_entries = [e for e in inv["entries"] if e["norm"].endswith(".e")]
    ps3_only_e_set = set(inv["ps3_only_e"])

    # Load Xbox 360 JP corpus + final verified release_proofread.json
    jp360_recs = json.load(open(JP360_TEXT_JSON, encoding="utf-8"))["records"]
    pr_raw = json.load(open(RELEASE_PROOFREAD, encoding="utf-8"))
    pr_map = {}
    for it in pr_raw["entries"]:
        sid = it["stable_id"]
        fpart, rest = sid.split("#text:", 1)
        bpart, _lang, idpart = rest.split("/", 2)
        pr_map[(fpart.lower().replace("\\", "/"), int(bpart), int(idpart))] = it["new_proofread"]

    # Build lookup indexes from Xbox 360 JP (ONLY .e files, plus global index)
    x360_by_key = {}
    x360_by_file_hex = defaultdict(list)
    x360_by_file_vis = defaultdict(list)
    x360_global_hex = {}
    x360_global_vis = {}

    for r in jp360_recs:
        f = r["file"].lower().replace("\\", "/")
        k = (f, int(r["blob"]), int(r["id"]))
        hx = r["jp_hex"]
        txt = r["jp_text"]
        vis = norm_visible(txt)
        zh = pr_map.get(k, "")
        rec = {"key": k, "jp_hex": hx, "jp_text": txt, "vis": vis, "zh": zh}
        x360_by_key[k] = rec
        if hx:
            x360_by_file_hex[(f, hx)].append(rec)
            if hx not in x360_global_hex or (not x360_global_hex[hx]["zh"] and zh):
                x360_global_hex[hx] = rec
        if vis:
            x360_by_file_vis[(f, vis)].append(rec)
            if vis not in x360_global_vis or (not x360_global_vis[vis]["zh"] and zh):
                x360_global_vis[vis] = rec

    # Load 1.39 PS3 external-only ref keys (from trustybell_external_only_ref.jsonl)
    ext_ps3_keys = {}
    if os.path.isfile(EXT_REF_JSONL):
        for ln in open(EXT_REF_JSONL, encoding="utf-8"):
            obj = json.loads(ln)
            if obj.get("ps3_text"):
                ext_ps3_keys[(obj["file"].lower().replace("\\", "/"), int(obj["blob"]), int(obj["id"]))] = obj["ps3_text"]

    # Stream all 739 PS3 .e files from archives
    by_archive = defaultdict(list)
    for e in e_entries:
        by_archive[e["archive"]].append(e)

    ps3_records = []
    stats = Counter()
    lang_sets = Counter()
    field_0c_hist = Counter()
    ib_tag_hist = Counter()
    ps3_files_with_btx = 0
    ps3_total_blobs = 0
    zero_next_blobs = []
    ps3_only_file_details = []
    shared_modified_by_file = Counter()
    shared_modified_samples = defaultdict(list)
    ext_ps3_ref_hits = 0

    for arc_name, ents in sorted(by_archive.items()):
        arc_path = os.path.join(PS3_ARCHIVES, arc_name)
        with open(arc_path, "rb") as af:
            for e in sorted(ents, key=lambda x: x["offset"]):
                af.seek(e["offset"])
                data = af.read(e["size"])
                blobs, rejected = scan_btx_strict(data)
                rel = e["norm"]
                is_ps3_only = rel in ps3_only_e_set
                if not blobs:
                    continue
                ps3_files_with_btx += 1
                file_rec_count = 0
                file_new_count = 0
                file_samples = []
                for b_idx, blob in enumerate(blobs):
                    ps3_total_blobs += 1
                    lang_sets[tuple(blob["lang_order"])] += 1
                    if "JPN " not in blob["subblocks"]:
                        continue
                    sb = blob["subblocks"]["JPN "]
                    field_0c_hist[sb["field_0c"]] += 1
                    if sb["nxt"] == 0:
                        zero_next_blobs.append({"file": rel, "blob": b_idx, "is_last": sb["is_last"]})
                    for sid, raw_bytes in sorted(sb["entries"].items()):
                        file_rec_count += 1
                        hx = raw_bytes.hex()
                        txt = raw_bytes.decode("cp932", "replace")
                        vis = norm_visible(txt)
                        for m in IB_TAG_RE.findall(txt):
                            ib_tag_hist[m] += 1
                        k = (rel, b_idx, sid)

                        # Classify alignment
                        if not vis or not has_jp_or_cjk(vis):
                            cls = "EMPTY_OR_NON_CJK"
                            has_zh = False
                        elif k in x360_by_key and x360_by_key[k]["jp_hex"] == hx:
                            cls = "EXACT_KEY_AND_JP_MATCH"
                            has_zh = bool(x360_by_key[k]["zh"])
                        elif k in x360_by_key and x360_by_key[k]["vis"] == vis:
                            cls = "EXACT_KEY_TAG_DIFF_ONLY"
                            has_zh = bool(x360_by_key[k]["zh"])
                        elif (rel, hx) in x360_by_file_hex:
                            cls = "SHIFTED_SAME_FILE_EXACT_JP"
                            has_zh = any(x["zh"] for x in x360_by_file_hex[(rel, hx)])
                        elif (rel, vis) in x360_by_file_vis:
                            cls = "SHIFTED_SAME_FILE_VIS_MATCH"
                            has_zh = any(x["zh"] for x in x360_by_file_vis[(rel, vis)])
                        elif hx in x360_global_hex:
                            cls = "GLOBAL_EXACT_JP_MATCH"
                            has_zh = bool(x360_global_hex[hx]["zh"])
                        elif vis in x360_global_vis:
                            cls = "GLOBAL_VIS_MATCH"
                            has_zh = bool(x360_global_vis[vis]["zh"])
                        elif is_ps3_only:
                            cls = "PS3_ONLY_NEW_FILE_STORY"
                            has_zh = False
                            file_new_count += 1
                            if k in ext_ps3_keys:
                                ext_ps3_ref_hits += 1
                        else:
                            cls = "SHARED_FILE_NEW_OR_EDITED"
                            has_zh = False
                            shared_modified_by_file[rel] += 1
                            if len(shared_modified_samples[rel]) < 3:
                                shared_modified_samples[rel].append({"blob": b_idx, "id": sid, "ps3_jp": txt[:80], "x360_same_key": x360_by_key[k]["jp_text"][:80] if k in x360_by_key else None})
                            if k in ext_ps3_keys:
                                ext_ps3_ref_hits += 1

                        stats[cls] += 1
                        if has_zh:
                            stats["ALIGNED_WITH_READY_ZH"] += 1
                        if is_ps3_only and len(file_samples) < 3 and vis and has_jp_or_cjk(vis):
                            file_samples.append(f"#{b_idx}/{sid}: {txt[:60]}")
                        ps3_records.append({
                            "file": rel, "blob": b_idx, "id": sid,
                            "cls": cls, "has_zh": has_zh,
                            "jp_bytes": len(raw_bytes), "jp_text": txt,
                        })
                if is_ps3_only:
                    ps3_only_file_details.append({
                        "file": rel, "archive": arc_name,
                        "blobs": len(blobs), "total_strings": file_rec_count,
                        "unmatched_new_strings": file_new_count,
                        "samples": file_samples,
                    })

    ps3_only_file_details.sort(key=lambda x: (-x["unmatched_new_strings"], x["file"]))
    top_shared_mod = [
        {"file": fn, "new_or_edited_count": cnt, "samples": shared_modified_samples[fn]}
        for fn, cnt in shared_modified_by_file.most_common(35)
    ]

    total_cjk = sum(v for k, v in stats.items() if k not in ("EMPTY_OR_NON_CJK", "ALIGNED_WITH_READY_ZH"))
    auto_aligned = (
        stats["EXACT_KEY_AND_JP_MATCH"]
        + stats["EXACT_KEY_TAG_DIFF_ONLY"]
        + stats["SHIFTED_SAME_FILE_EXACT_JP"]
        + stats["SHIFTED_SAME_FILE_VIS_MATCH"]
        + stats["GLOBAL_EXACT_JP_MATCH"]
        + stats["GLOBAL_VIS_MATCH"]
    )
    unaligned_new = stats["PS3_ONLY_NEW_FILE_STORY"] + stats["SHARED_FILE_NEW_OR_EDITED"]

    report = {
        "ps3_e_files_scanned": len(e_entries),
        "ps3_e_files_with_btx": ps3_files_with_btx,
        "ps3_e_btx_blobs": ps3_total_blobs,
        "ps3_e_total_jpn_records": len(ps3_records),
        "lang_orders": {str(k): v for k, v in lang_sets.items()},
        "field_0c_hist": {str(k): v for k, v in field_0c_hist.items()},
        "zero_next_blobs": zero_next_blobs,
        "ps3_ib_button_tags": dict(ib_tag_hist.most_common()),
        "alignment_summary": {
            "total_records": len(ps3_records),
            "empty_or_non_cjk": stats["EMPTY_OR_NON_CJK"],
            "total_cjk_records": total_cjk,
            "auto_aligned_total": auto_aligned,
            "auto_aligned_pct_of_cjk": round(100.0 * auto_aligned / max(1, total_cjk), 2),
            "aligned_with_ready_zh": stats["ALIGNED_WITH_READY_ZH"],
            "unaligned_new_total": unaligned_new,
            "unaligned_pct_of_cjk": round(100.0 * unaligned_new / max(1, total_cjk), 2),
            "breakdown": dict(stats),
            "ext_139_ps3_ref_hits_on_unaligned": ext_ps3_ref_hits,
        },
        "ps3_only_e_with_btx_count": len(ps3_only_file_details),
        "ps3_only_e_details": ps3_only_file_details,
        "top_shared_files_with_new_or_edited_lines": top_shared_mod,
    }
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    with open(OUT_PS3_TEXT, "w", encoding="utf-8") as f:
        json.dump(ps3_records, f, ensure_ascii=False)

    print("=== PS3 .e BTX ALIGNMENT AUDIT ===")
    print(f"Scanned {len(e_entries)} .e files -> {ps3_files_with_btx} with BTX, {ps3_total_blobs} blobs, {len(ps3_records)} JPN strings")
    print(f"Lang orders: {dict(lang_sets)}")
    print(f"field_0c: {dict(field_0c_hist)}, zero_next: {len(zero_next_blobs)}")
    print(f"PS3 <ib*> button tags: {dict(ib_tag_hist.most_common(12))}")
    print(f"\nCJK records: {total_cjk} (non-CJK/empty: {stats['EMPTY_OR_NON_CJK']})")
    print(f"  Auto-aligned from 360 JP : {auto_aligned} ({100*auto_aligned/max(1,total_cjk):.2f}%) | ready ZH-CN={stats['ALIGNED_WITH_READY_ZH']}")
    for k in ("EXACT_KEY_AND_JP_MATCH", "EXACT_KEY_TAG_DIFF_ONLY", "SHIFTED_SAME_FILE_EXACT_JP", "SHIFTED_SAME_FILE_VIS_MATCH", "GLOBAL_EXACT_JP_MATCH", "GLOBAL_VIS_MATCH"):
        print(f"    {k:30s}: {stats[k]:6d}")
    print(f"  Unaligned PS3-new/edited : {unaligned_new} ({100*unaligned_new/max(1,total_cjk):.2f}%) | 1.39 PS3 ref hits={ext_ps3_ref_hits}")
    print(f"    PS3_ONLY_NEW_FILE_STORY       : {stats['PS3_ONLY_NEW_FILE_STORY']:6d} (across {len(ps3_only_file_details)} PS3-only .e files)")
    print(f"    SHARED_FILE_NEW_OR_EDITED     : {stats['SHARED_FILE_NEW_OR_EDITED']:6d} (across {len(shared_modified_by_file)} shared .e files)")
    print("\nTop 20 PS3-only .e files by new story strings:")
    for d in ps3_only_file_details[:20]:
        print(f"  {d['file']:26s}: {d['unmatched_new_strings']:4d} new / {d['total_strings']:4d} tot | {d['samples'][:1]}")
    print("\nTop 15 shared .e files with PS3-added/edited strings:")
    for d in top_shared_mod[:15]:
        print(f"  {d['file']:26s}: {d['new_or_edited_count']:4d} new/edited")
    print(f"Saved {OUT_JSON}")


if __name__ == "__main__":
    main()
