"""Stage 2c: Deep inspection of PS3 shared-file text diffs, 1.39 external reference coverage,
and PS3 Mode A (0-byte delta) BTX byte-capacity audit on all aligned strings!"""
import json
import os
import re
import struct
import sys
from collections import Counter, defaultdict

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from build_charmap_and_audit_text import encode_text_to_bytes
from btx_strict import scan_btx_strict

PS3_ARCHIVES = r"D:\Trusty Bell - Chopin no Yume Reprise (Japan)\Trusty Bell - Chopin no Yume Reprise (Japan)\PS3_GAME\USRDIR\archives"
PS3_INV_JSON = r"e:\Gemini\trustybell_analysis\work\ps3_audit\ps3_archives_inventory.json"
PS3_ALL_JSON = r"e:\Gemini\trustybell_analysis\work\ps3_audit\ps3_e_text_all.json"
DEEP_DIFF_JSON = r"e:\Gemini\trustybell_analysis\work\ps3_audit\ps3_deep_text_diff.json"
ALIGN_JSON = r"e:\Gemini\trustybell_analysis\work\ps3_audit\ps3_text_alignment_audit.json"
X360_JP_ALL = r"e:\Gemini\trustybell_analysis\work\jp_text_all.json"
X360_FINAL_ZH = r"e:\Gemini\trustybell_analysis\output\porting_audit\release_proofread.json"
CHARMAP_JSON = r"e:\Gemini\trustybell_analysis\output\font_rebuild\new_charmap.json"
EXT_REF_JSONL = r"e:\Gemini\trustybell_analysis\output\text\trustybell_external_only_ref.jsonl"
OUT_JSON = r"e:\Gemini\trustybell_analysis\work\ps3_audit\ps3_text_capacity_and_diff_samples.json"

CTRL_RE = re.compile(r"<[^>]+>")


def strip_ctrl(s: str) -> str:
    return CTRL_RE.sub("", s).replace("\\n", "\n")


def norm_loose(s: str) -> str:
    return re.sub(r"[\s\u3000、。，．・！？…ー―－「」『』（）\(\)\.!\?~～]", "", strip_ctrl(s))


def main():
    ps3_raw = json.load(open(PS3_ALL_JSON, encoding="utf-8"))
    ps3_recs = ps3_raw["records"] if isinstance(ps3_raw, dict) else ps3_raw
    x360_recs = json.load(open(X360_JP_ALL, encoding="utf-8"))["records"]
    x360_zh_entries = json.load(open(X360_FINAL_ZH, encoding="utf-8"))["entries"]
    codes = {v["char"]: int(k, 16) for k, v in json.load(open(CHARMAP_JSON, encoding="utf-8"))["code_to_entry"].items()}
    inv_map = {e["norm"]: e for e in json.load(open(PS3_INV_JSON, encoding="utf-8"))["entries"]}
    ps3_only_e = set(json.load(open(PS3_INV_JSON, encoding="utf-8"))["ps3_only_e"])

    # Build Xbox 360 ZH lookup (final v1.0.4c!) from stable_id="file#text:blob/JPN/id"
    zh_by_key = {}
    for e in x360_zh_entries:
        sid = e["stable_id"]
        fn_part, rest = sid.split("#text:")
        b_part, _, id_part = rest.split("/")
        zh_by_key[(fn_part.lower(), int(b_part), int(id_part))] = e["new_proofread"]
    x360_by_key = {(r["file"].lower(), r["blob"], r["id"]): r for r in x360_recs}
    x360_by_file_raw = defaultdict(list)
    x360_by_file_vis = defaultdict(list)
    x360_by_file_loose = defaultdict(list)
    x360_global_raw = {}
    x360_global_vis = {}
    x360_global_loose = {}
    for r in x360_recs:
        fn = r["file"].lower()
        k = (fn, r["blob"], r["id"])
        zh = zh_by_key.get(k)
        if not zh:
            continue
        jp = r["jp_text"]
        vis = strip_ctrl(jp)
        ls = norm_loose(jp)
        x360_by_file_raw[(fn, jp)].append((k, zh))
        x360_by_file_vis[(fn, vis)].append((k, zh))
        if ls:
            x360_by_file_loose[(fn, ls)].append((k, zh))
        x360_global_raw.setdefault(jp, (k, zh))
        x360_global_vis.setdefault(vis, (k, zh))
        if ls:
            x360_global_loose.setdefault(ls, (k, zh))

    # 1. Inspect 1.39 external reference JSONL properly!
    ext_by_key = {}
    ext_status = Counter()
    ext_ps3_files = Counter()
    with open(EXT_REF_JSONL, encoding="utf-8") as f:
        for line in f:
            obj = json.loads(line)
            st = obj.get("status", "")
            ext_status[st] += 1
            cn_ps3 = obj.get("cn_ps3", "")
            if cn_ps3:
                fk = (obj["file"].lower(), obj["blob"], obj["id"])
                ext_by_key[fk] = cn_ps3
                ext_ps3_files[obj["file"].lower()] += 1
    print("=== 1.39 EXTERNAL REF JSONL SCHEMA ===")
    print(f"Statuses: {dict(ext_status)} | Total entries with cn_ps3: {len(ext_by_key)}")
    print(f"Top files with cn_ps3: {ext_ps3_files.most_common(12)}")

    # 2. Match PS3 records -> Xbox360 ZH (for capacity test) & check unaligned records vs ext_by_key + collect shared diff samples!
    aligned_zh = {}  # (file, blob, id) -> zh_text (with PS3 controls if visible match)
    unaligned_gameplay = []
    ext_ref_hits = 0
    ext_ref_by_cat = Counter()
    shared_samples = defaultdict(list)

    for r in ps3_recs:
        fn = r["file"]
        k = (fn, r["blob"], r["id"])
        jp = r["jp_text"]
        vis = strip_ctrl(jp)
        if not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", vis):
            continue
        ls = norm_loose(jp)
        matched_zh = None
        # Priority matching matching stage2b
        if k in x360_by_key and k in zh_by_key:
            xjp = x360_by_key[k]["jp_text"]
            if xjp == jp or strip_ctrl(xjp) == vis:
                matched_zh = zh_by_key[k]
        if matched_zh is None and (fn, jp) in x360_by_file_raw:
            matched_zh = x360_by_file_raw[(fn, jp)][0][1]
        if matched_zh is None and (fn, vis) in x360_by_file_vis:
            matched_zh = x360_by_file_vis[(fn, vis)][0][1]
        if matched_zh is None and jp in x360_global_raw:
            matched_zh = x360_global_raw[jp][1]
        if matched_zh is None and vis in x360_global_vis:
            matched_zh = x360_global_vis[vis][1]
        if matched_zh is None and ls and (fn, ls) in x360_by_file_loose:
            matched_zh = x360_by_file_loose[(fn, ls)][0][1]
        if matched_zh is None and ls and ls in x360_global_loose:
            matched_zh = x360_global_loose[ls][1]

        if matched_zh is not None:
            aligned_zh[k] = matched_zh
        else:
            if fn == "cfdata/zzz01.e":
                continue
            cat = "PS3_ONLY_FILE" if fn in ps3_only_e else "SHARED_FILE_DIFF"
            hit = ext_by_key.get(k)
            if hit:
                ext_ref_hits += 1
                ext_ref_by_cat[cat] += 1
            unaligned_gameplay.append({"file": fn, "blob": r["blob"], "id": r["id"], "cat": cat, "jp": jp, "has_ext_ref": bool(hit)})
            if cat == "SHARED_FILE_DIFF" and fn in ("cfdata/e6060.e", "cfdata/e7080.e", "cfdata/e4190.e", "cfdata/e7010.e", "cfdata/e6050.e") and len(shared_samples[fn]) < 5:
                x_same_id = x360_by_key.get(k, {}).get("jp_text", "<NO_SAME_ID_IN_360>")
                shared_samples[fn].append({"blob": r["blob"], "id": r["id"], "ps3_jp": jp[:90], "x360_same_id_jp": x_same_id[:90], "ext_ref_cn": (hit or "")[:60]})

    print(f"\n=== UNALIGNED GAMEPLAY ({len(unaligned_gameplay)}) vs 1.39 PS3 REF COVERAGE ===")
    print(f"Exact (file, blob, id) hits in 1.39 cn_ps3 ref: {ext_ref_hits} / {len(unaligned_gameplay)} | by cat: {dict(ext_ref_by_cat)}")
    # Also check unique vis strings covered by 1.39 ref!
    vis_all = {strip_ctrl(u["jp"]) for u in unaligned_gameplay}
    vis_cov = {strip_ctrl(u["jp"]) for u in unaligned_gameplay if u["has_ext_ref"]}
    print(f"Unique unaligned vis strings: {len(vis_all)} | covered by 1.39 cn_ps3 ref (for reference only): {len(vis_cov)}")

    print("\n=== SHARED FILE DIFF SAMPLES (WHY DID THEY DIFFER?) ===")
    for fn, samps in shared_samples.items():
        print(f"  [{fn}]")
        for s in samps[:3]:
            print(f"    b{s['blob']}#{s['id']} PS3 : {s['ps3_jp']}")
            print(f"           360 : {s['x360_same_id_jp']}")

    # 3. PS3 MODE A (0-BYTE DELTA) BTX CAPACITY AUDIT on all aligned blobs!
    #    For every PS3 BTX blob with >=1 aligned string, compute original JPN string-pool bytes vs
    #    deduplicated pool bytes if aligned strings are replaced with our ZH-CN encodings (unaligned kept as original JP bytes).
    by_file_blob = defaultdict(list)
    for r in ps3_recs:
        by_file_blob[(r["file"], r["blob"])].append(r)

    blobs_checked = 0
    blobs_fit_mode_a = 0
    blobs_overflow = []
    enc_errors = 0
    npad_files = 0
    ntx3_align_128 = Counter()

    # Group by archive to read each file once
    files_needed = sorted({fn for fn, _ in by_file_blob})
    for fn in files_needed:
        e = inv_map[fn]
        with open(os.path.join(PS3_ARCHIVES, e["archive"]), "rb") as f:
            f.seek(e["offset"])
            data = f.read(e["size"])
        if b"NPAD" in data:
            npad_files += 1
        # Check NTX3 alignment in .e files
        pos = 0
        while True:
            idx = data.find(b"NTX3", pos)
            if idx < 0:
                break
            ntx3_align_128[idx % 128 == 0] += 1
            pos = idx + 4

        # Find all valid BTX blobs in this file
        btx_list, _ = scan_btx_strict(data)
        blobs_in_fn = sorted({b for f2, b in by_file_blob if f2 == fn})
        for bi in blobs_in_fn:
            if bi >= len(btx_list):
                continue
            parsed = btx_list[bi]
            if "JPN " not in parsed["subblocks"]:
                continue
            jp_blk = parsed["subblocks"]["JPN "]
            orig_pool_cap = jp_blk["avail_pool_bytes"]
            # Simulate Mode A deduplicated string pool
            seen = set()
            new_pool_bytes = 0
            any_aligned = False
            for rid, orig_bytes in jp_blk["entries"].items():
                k = (fn, bi, rid)
                if k in aligned_zh:
                    any_aligned = True
                    try:
                        b = encode_text_to_bytes(aligned_zh[k], codes)
                    except Exception:
                        enc_errors += 1
                        b = orig_bytes
                else:
                    b = orig_bytes
                if b not in seen:
                    seen.add(b)
                    new_pool_bytes += len(b) + 1
            if not any_aligned:
                continue
            blobs_checked += 1
            if new_pool_bytes <= orig_pool_cap:
                blobs_fit_mode_a += 1
            else:
                blobs_overflow.append({
                    "file": fn,
                    "blob": bi,
                    "orig_cap": orig_pool_cap,
                    "new_bytes": new_pool_bytes,
                    "delta": new_pool_bytes - orig_pool_cap,
                    "lang_count": len(parsed["subblocks"]),
                })

    blobs_overflow.sort(key=lambda x: -x["delta"])
    print("\n=== PS3 MODE A (0-BYTE DELTA) BTX CAPACITY AUDIT (ALIGNED STRINGS) ===")
    print(f"Blobs checked: {blobs_checked} | FIT Mode A (<= orig JPN pool): {blobs_fit_mode_a} ({blobs_fit_mode_a*100/max(1,blobs_checked):.2f}%) | OVERFLOW: {len(blobs_overflow)} | enc_errors: {enc_errors}")
    if blobs_overflow:
        print(f"  Overflow details (top 10): {blobs_overflow[:10]}")
    print(f"PS3 .e NPAD presence: {npad_files}/{len(files_needed)} files | NTX3 128B aligned: {dict(ntx3_align_128)}")

    out = {
        "ext_139_ref": {
            "status_counts": dict(ext_status),
            "total_cn_ps3_entries": len(ext_by_key),
            "exact_hits_on_unaligned_gameplay": ext_ref_hits,
            "hits_by_cat": dict(ext_ref_by_cat),
            "unique_unaligned_vis": len(vis_all),
            "unique_unaligned_vis_with_139_ref": len(vis_cov),
        },
        "shared_file_diff_samples": dict(shared_samples),
        "mode_a_capacity": {
            "blobs_checked": blobs_checked,
            "blobs_fit": blobs_fit_mode_a,
            "blobs_overflow_count": len(blobs_overflow),
            "blobs_overflow": blobs_overflow,
            "enc_errors": enc_errors,
            "npad_files": npad_files,
            "ntx3_128b_aligned": {str(k): v for k, v in ntx3_align_128.items()},
        },
    }
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f"Saved {OUT_JSON}")


if __name__ == "__main__":
    main()
