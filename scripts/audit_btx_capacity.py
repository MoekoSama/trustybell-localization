"""True per-blob BTX byte-budget capacity auditor (P0-3).

Reads actual binary BTX headers and language sub-block boundaries across all 761 JP blobs
(23 in default.xex + 738 in 545 .e containers) via btx_strict.scan_btx_strict():
- Never uses sub-block +0x0C as capacity (tracks its observed values: 0 vs 932, kept read-only).
- Explicitly audits hno02.e and kzf01.e blob 1 (where next=0) and preserves unknown tails.
- Computes exact available string-pool bytes = legal_sub_end - (q + etab + 8 * count).
- Evaluates THREE real writeback scenarios on the exact final bytes:
    1. safe_360_quarantined: our hardened build_triline_corpus.py policy (only safe non-quarantined non-empty 360 -> JP fallback; NO PS3 fallback!)
    2. raw_360_all: 360 -> JP (historical baseline)
    3. raw_360_ps3_fallback: 360 -> PS3 -> JP (regression proof: MUST fail on cfdata/prs01.e#0/0 by +74 B!)
- Exports per-blob manifest output/analysis/btx_capacity_manifest.json + regression report.
"""
import json
import os
import sys
from collections import Counter

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from btx_strict import scan_btx_strict
from build_triline_corpus import parse_csv_row_strict

UNPACKED = r"e:\Gemini\trustybell_analysis\work\jp_unpacked"
XEX_UNPACKED = r"e:\Gemini\trustybell_analysis\work\default_jp_unpacked.xex"
CSV_360 = r"d:\1.39更新包\mods\trustybell_zhcn\assets\text\JPN.csv"
CSV_PS3 = r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\text\JPN.csv"
CORPUS_JSONL = r"e:\Gemini\trustybell_analysis\output\text\trustybell_zh_jp_proofread_full.jsonl"
OUT_PATH = r"e:\Gemini\trustybell_analysis\output\analysis\btx_capacity_manifest.json"


def load_raw_csv_bytes(path: str):
    out = {}
    for lno, line in enumerate(open(path, "rb").read().split(b"\n"), 1):
        if not line.strip() or line.startswith(b"#"):
            continue
        f = parse_csv_row_strict(line, os.path.basename(path), lno)
        if f[0] == b"file" and lno == 1:
            continue
        key = (f[0].decode("ascii").lower().replace("\\", "/"), int(f[1] or 0), int(f[2]))
        out[key] = f[3]
    return out


def dedup_pool_bytes(entries: dict) -> int:
    uniq = set(entries.values())
    return sum(len(s) + 1 for s in uniq)


def main():
    raw_360 = load_raw_csv_bytes(CSV_360)
    raw_ps3 = load_raw_csv_bytes(CSV_PS3)

    # Load hardened corpus decisions (to compute exact safe_360_quarantined writeback bytes!)
    safe_write_bytes = {}
    for ln in open(CORPUS_JSONL, encoding="utf-8"):
        r = json.loads(ln)
        k = (r["file"], r["blob"], r["id"])
        if r["primary_source"] == "cn_360_candidate":
            safe_write_bytes[k] = bytes.fromhex(r["cn360_hex"])
        else:
            safe_write_bytes[k] = bytes.fromhex(r["jp_hex"])

    # Scan ALL unpacked .e files + default_jp_unpacked.xex using strict BTX parser
    targets = []
    for r, _, files in os.walk(UNPACKED):
        for fn in sorted(files):
            if fn.lower().endswith(".e"):
                full = os.path.join(r, fn)
                rel = os.path.relpath(full, UNPACKED).replace("\\", "/").lower()
                targets.append((rel, full))
    targets.sort()
    targets.append(("default.xex", XEX_UNPACKED))

    per_blob = []
    rejected_all = []
    field_0c_hist = Counter()
    zero_next_jpn = []
    scenario_stats = {
        "safe_360_quarantined": {"xex_ok": 0, "xex_over": 0, "e_ok": 0, "e_over": 0, "xex_exact_full": [], "e_exact_full": 0, "overflows": []},
        "raw_360_all": {"xex_ok": 0, "xex_over": 0, "e_ok": 0, "e_over": 0, "xex_exact_full": [], "e_exact_full": 0, "overflows": []},
        "raw_360_ps3_fallback": {"xex_ok": 0, "xex_over": 0, "e_ok": 0, "e_over": 0, "xex_exact_full": [], "e_exact_full": 0, "overflows": []},
    }

    for rel, full in targets:
        data = open(full, "rb").read()
        blobs, rejected = scan_btx_strict(data)
        for rej in rejected:
            rej["file"] = rel
            rejected_all.append(rej)
        is_xex = (rel == "default.xex")
        for b_idx, blob in enumerate(blobs):
            if "JPN " not in blob["subblocks"]:
                continue
            sb = blob["subblocks"]["JPN "]
            field_0c_hist[sb["field_0c"]] += 1
            if sb["nxt"] == 0:
                zero_next_jpn.append({"file": rel, "blob": b_idx, "is_last": sb["is_last"], "avail_pool_bytes": sb["avail_pool_bytes"], "field_0c": sb["field_0c"]})

            jp_entries = sb["entries"]
            avail = sb["avail_pool_bytes"]
            jp_dedup = dedup_pool_bytes(jp_entries)

            # Build the 3 scenario byte maps
            sc_maps = {
                "safe_360_quarantined": {sid: safe_write_bytes.get((rel, b_idx, sid), raw_jp) for sid, raw_jp in jp_entries.items()},
                "raw_360_all": {sid: raw_360.get((rel, b_idx, sid), raw_jp) for sid, raw_jp in jp_entries.items()},
                "raw_360_ps3_fallback": {sid: raw_360.get((rel, b_idx, sid), raw_ps3.get((rel, b_idx, sid), raw_jp)) for sid, raw_jp in jp_entries.items()},
            }

            sc_out = {}
            for sname, emap in sc_maps.items():
                need = dedup_pool_bytes(emap)
                margin = avail - need
                changed = any(emap[sid] != jp_entries[sid] for sid in jp_entries)
                st = scenario_stats[sname]
                if margin >= 0:
                    if is_xex:
                        st["xex_ok"] += 1
                        if margin == 0:
                            st["xex_exact_full"].append(b_idx)
                    else:
                        st["e_ok"] += 1
                        if margin == 0:
                            st["e_exact_full"] += 1
                else:
                    if is_xex:
                        st["xex_over"] += 1
                    else:
                        st["e_over"] += 1
                    st["overflows"].append({
                        "file": rel,
                        "blob": b_idx,
                        "avail": avail,
                        "need": need,
                        "overflow_bytes": -margin,
                    })
                sc_out[sname] = {"need_bytes": need, "margin_bytes": margin, "changed": changed, "fits": margin >= 0}

            per_blob.append({
                "file": rel,
                "blob": b_idx,
                "btx_offset_hex": hex(blob["offset"]),
                "btx_size": blob["size"],
                "nlangs": blob["nlangs"],
                "jpn_q_hex": hex(sb["q"]),
                "jpn_nxt": sb["nxt"],
                "jpn_field_0c": sb["field_0c"],
                "jpn_is_last": sb["is_last"],
                "entry_count": sb["count"],
                "avail_pool_bytes": avail,
                "jp_actual_used_span": sb["actual_used_span"],
                "jp_dedup_bytes": jp_dedup,
                "unknown_tail_bytes": sb["unknown_tail_bytes"],
                "scenarios": sc_out,
            })

    # Assert known regression sample cfdata/prs01.e#0/0!
    prs_ov = [o for o in scenario_stats["raw_360_ps3_fallback"]["overflows"] if o["file"] == "cfdata/prs01.e" and o["blob"] == 0]
    assert len(prs_ov) == 1 and prs_ov[0]["avail"] == 1 and prs_ov[0]["need"] == 75 and prs_ov[0]["overflow_bytes"] == 74, f"Regression mismatch on prs01.e: {prs_ov}"
    assert len(scenario_stats["safe_360_quarantined"]["overflows"]) == 0, "Unexpected overflow in safe_360_quarantined!"

    report = {
        "total_jpn_subblocks_audited": len(per_blob),
        "field_0c_histogram": {str(k): v for k, v in field_0c_hist.items()},
        "zero_next_jpn_subblocks": zero_next_jpn,
        "rejected_btx_magic_candidates": rejected_all,
        "scenario_summary": scenario_stats,
        "per_blob": per_blob,
    }
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    tmp = OUT_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    os.replace(tmp, OUT_PATH)

    print(f"Audited {len(per_blob)} JPN BTX sub-blocks (rejected false BTX magics: {len(rejected_all)})")
    print(f"field_0c histogram: {dict(field_0c_hist)}")
    print(f"zero_next JPN sub-blocks: {zero_next_jpn}")
    for sname, st in scenario_stats.items():
        print(f"  [{sname}] XEX={st['xex_ok']}/{st['xex_ok']+st['xex_over']} (exact_full={st['xex_exact_full']}), .e={st['e_ok']}/{st['e_ok']+st['e_over']} (exact_full={st['e_exact_full']}), overflows={st['overflows']}")
    print(f"Rejected BTX candidates: {rejected_all}")
    print(f"Saved {OUT_PATH}")


if __name__ == "__main__":
    main()
