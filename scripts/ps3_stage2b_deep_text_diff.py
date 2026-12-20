"""Stage 2b: Deep text diff analysis on PS3 .e unaligned records:
- Separate trivial punctuation/whitespace-only edits from truly rewritten/new PS3 dialogue
- Deduplicate unique strings across e6060* variants and debug room zzz01.e to compute TRUE net translation workload
- Audit ALL <...> markup tags in PS3 .e vs Xbox 360 .e (including PS3 button icons / prompts)
- Inspect PS3 BTX Mode A byte capacity on aligned records!
- List all 42 PS3-only .e files with BTX grouped by story chapter / dungeon!
"""
import json
import os
import re
import sys
from collections import Counter, defaultdict

PS3_TEXT_JSON = r"e:\Gemini\trustybell_analysis\work\ps3_audit\ps3_e_text_all.json"
PS3_AUDIT_JSON = r"e:\Gemini\trustybell_analysis\work\ps3_audit\ps3_text_alignment_audit.json"
JP360_TEXT_JSON = r"e:\Gemini\trustybell_analysis\work\jp_text_all.json"
RELEASE_PROOFREAD = r"e:\Gemini\trustybell_analysis\output\porting_audit\release_proofread.json"
EXT_REF_JSONL = r"e:\Gemini\trustybell_analysis\output\text\trustybell_external_only_ref.jsonl"
OUT_JSON = r"e:\Gemini\trustybell_analysis\work\ps3_audit\ps3_deep_text_diff.json"

TAG_RE = re.compile(r"<[^>]*>|\\n")
PUNCT_WS_RE = re.compile(r"[\s\u3000、。，．！？!?,.\-―—…・「」『』（）()【】《》~～:：;；]+")
SINGLE_TAG_RE = re.compile(r"<([a-zA-Z#\"]+)[^>]*>")


def strip_punct(s: str) -> str:
    return PUNCT_WS_RE.sub("", TAG_RE.sub("", s))


def main():
    ps3_recs = json.load(open(PS3_TEXT_JSON, encoding="utf-8"))
    jp360_recs = json.load(open(JP360_TEXT_JSON, encoding="utf-8"))["records"]
    pr_raw = json.load(open(RELEASE_PROOFREAD, encoding="utf-8"))
    pr_map = {}
    for it in pr_raw["entries"]:
        fpart, rest = it["stable_id"].split("#text:", 1)
        bpart, _lang, idpart = rest.split("/", 2)
        pr_map[(fpart.lower().replace("\\", "/"), int(bpart), int(idpart))] = it["new_proofread"]

    # Build stripped-punctuation index of Xbox 360 JP
    x360_by_file_np = defaultdict(list)
    x360_global_np = {}
    x360_tags = Counter()
    for r in jp360_recs:
        f = r["file"].lower().replace("\\", "/")
        k = (f, int(r["blob"]), int(r["id"]))
        t = r["jp_text"]
        for tg in SINGLE_TAG_RE.findall(t):
            x360_tags[tg] += 1
        np_s = strip_punct(t)
        if np_s:
            rec = {"key": k, "jp": t, "zh": pr_map.get(k, "")}
            x360_by_file_np[(f, np_s)].append(rec)
            if np_s not in x360_global_np or (not x360_global_np[np_s]["zh"] and rec["zh"]):
                x360_global_np[np_s] = rec

    # Check PS3 tags & refine unaligned records
    ps3_tags = Counter()
    punct_only_same_file = 0
    punct_only_global = 0
    punct_samples = []
    truly_new_non_zzz = []
    truly_new_zzz = []
    truly_new_ps3only = []
    truly_new_shared_non_zzz = []

    for r in ps3_recs:
        t = r["jp_text"]
        for tg in SINGLE_TAG_RE.findall(t):
            ps3_tags[tg] += 1
        if r["cls"] not in ("PS3_ONLY_NEW_FILE_STORY", "SHARED_FILE_NEW_OR_EDITED"):
            continue
        f = r["file"]
        np_s = strip_punct(t)
        if (f, np_s) in x360_by_file_np:
            punct_only_same_file += 1
            if len(punct_samples) < 12:
                punct_samples.append({"file": f, "id": r["id"], "ps3": t[:70], "x360": x360_by_file_np[(f, np_s)][0]["jp"][:70]})
            continue
        if np_s in x360_global_np:
            punct_only_global += 1
            if len(punct_samples) < 12:
                punct_samples.append({"file": f, "id": r["id"], "ps3": t[:70], "x360": x360_global_np[np_s]["jp"][:70]})
            continue

        # Truly new / rewritten PS3 Japanese line!
        if f == "cfdata/zzz01.e":
            truly_new_zzz.append(r)
        else:
            truly_new_non_zzz.append(r)
            if r["cls"] == "PS3_ONLY_NEW_FILE_STORY":
                truly_new_ps3only.append(r)
            else:
                truly_new_shared_non_zzz.append(r)

    # Deduplicate unique visible JP strings among truly new non-zzz01 lines
    uniq_new_all = {}
    uniq_new_ps3only = {}
    uniq_new_shared = {}
    for r in truly_new_non_zzz:
        vis = TAG_RE.sub("", r["jp_text"]).strip()
        uniq_new_all.setdefault(vis, []).append(r["file"])
    for r in truly_new_ps3only:
        vis = TAG_RE.sub("", r["jp_text"]).strip()
        uniq_new_ps3only.setdefault(vis, []).append(r["file"])
    for r in truly_new_shared_non_zzz:
        vis = TAG_RE.sub("", r["jp_text"]).strip()
        uniq_new_shared.setdefault(vis, []).append(r["file"])

    # Count total JP chars in unique truly-new gameplay lines (translation workload!)
    total_jp_chars_new = sum(len(s) for s in uniq_new_all.keys())

    # Check PS3 button prompt strings (○×△□ / L1 / R1 / 〇 / ボタン) in PS3 .e files!
    btn_hits = Counter()
    for r in ps3_recs:
        t = r["jp_text"]
        for tok in ("○", "×", "△", "□", "L1", "R1", "L2", "R2", "Ｌ１", "Ｒ１", "Ｌ２", "Ｒ２", "START", "SELECT", "PSボタン", "<i", "<ib", "<ar"):
            if tok in t:
                btn_hits[tok] += 1

    # Check 1.39 external_only_ref file names
    ext_files = Counter()
    if os.path.isfile(EXT_REF_JSONL):
        for ln in open(EXT_REF_JSONL, encoding="utf-8"):
            obj = json.loads(ln)
            ext_files[obj["file"].lower().replace("\\", "/")] += 1

    # Group ALL 42 PS3-only .e files with BTX cleanly
    ps3_only_by_file = defaultdict(list)
    for r in truly_new_ps3only:
        ps3_only_by_file[r["file"]].append(r)

    ps3_only_table = []
    for fn in sorted(ps3_only_by_file.keys()):
        items = ps3_only_by_file[fn]
        # Find area title (usually short string without <w> or id=0)
        area = next((TAG_RE.sub("", x["jp_text"]).strip() for x in items if "<w" not in x["jp_text"] and len(TAG_RE.sub("", x["jp_text"]).strip()) <= 24 and x["id"] == 0), "")
        sample = TAG_RE.sub("", items[0]["jp_text"]).strip()[:50]
        ps3_only_table.append({"file": fn, "truly_new_lines": len(items), "area_or_title": area, "sample": sample})

    # Top shared non-zzz01 files with truly new/rewritten lines
    shared_by_file = Counter(r["file"] for r in truly_new_shared_non_zzz)

    ps3_only_tags = sorted(set(ps3_tags.keys()) - set(x360_tags.keys()))
    x360_only_tags = sorted(set(x360_tags.keys()) - set(ps3_tags.keys()))

    out = {
        "punctuation_or_ws_only_recovered": {"same_file": punct_only_same_file, "global": punct_only_global, "total": punct_only_same_file + punct_only_global, "samples": punct_samples},
        "truly_new_lines": {
            "zzz01_debug_only": len(truly_new_zzz),
            "gameplay_non_zzz01_total": len(truly_new_non_zzz),
            "gameplay_in_ps3_only_files": len(truly_new_ps3only),
            "gameplay_in_shared_files": len(truly_new_shared_non_zzz),
            "unique_gameplay_lines_deduped": len(uniq_new_all),
            "unique_in_ps3_only_files": len(uniq_new_ps3only),
            "unique_in_shared_files": len(uniq_new_shared),
            "unique_gameplay_jp_char_count": total_jp_chars_new,
        },
        "tags_comparison": {
            "ps3_only_tags": {k: ps3_tags[k] for k in ps3_only_tags},
            "x360_only_tags": {k: x360_tags[k] for k in x360_only_tags},
            "ps3_button_token_hits": dict(btn_hits.most_common()),
        },
        "ext_139_ref_top_files": dict(ext_files.most_common(15)),
        "ps3_only_files_table": ps3_only_table,
        "top_shared_files_truly_new": [{"file": f, "count": c} for f, c in shared_by_file.most_common(25)],
    }
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    print("=== DEEP PS3 TEXT DIFF (AFTER PUNCTUATION/WS RECOVERY) ===")
    print(f"Recovered by punctuation/whitespace normalization: same_file={punct_only_same_file}, global={punct_only_global} (TOTAL={punct_only_same_file+punct_only_global})")
    for s in punct_samples[:6]:
        print(f"  [PUNCT DIFF] {s['file']}#{s['id']}: PS3={s['ps3']!r} | 360={s['x360']!r}")
    print(f"\nTRUE NEW / REWRITTEN PS3 .e LINES:")
    print(f"  Debug room zzz01.e             : {len(truly_new_zzz)}")
    print(f"  Gameplay non-zzz01 total       : {len(truly_new_non_zzz)} (PS3-only files={len(truly_new_ps3only)}, shared files={len(truly_new_shared_non_zzz)})")
    print(f"  UNIQUE gameplay lines (deduped): {len(uniq_new_all)} (~{total_jp_chars_new:,} JP chars)")
    print(f"\nTags diff: PS3-only={out['tags_comparison']['ps3_only_tags']} | 360-only={out['tags_comparison']['x360_only_tags']}")
    print(f"PS3 button tokens: {dict(btn_hits.most_common())}")
    print(f"1.39 ext_ref top files: {dict(ext_files.most_common(10))}")
    print(f"\nTop 20 shared files with TRULY new/rewritten PS3 lines:")
    for f, c in shared_by_file.most_common(20):
        print(f"  {f:28s}: {c:4d}")
    print(f"\nALL {len(ps3_only_table)} PS3-only .e files with truly new story lines:")
    for row in ps3_only_table:
        print(f"  {row['file']:24s}: {row['truly_new_lines']:3d} lines | title={row['area_or_title']!r} | {row['sample'][:38]!r}")


if __name__ == "__main__":
    main()
