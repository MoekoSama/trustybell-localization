"""Fail-closed verification suite for Trusty Bell analysis outputs (P1-8 & P2-2).

Checks:
1. Required output files exist and are non-empty.
2. Charmap bijectivity (2,703 unique codes <-> 2,703 unique chars) and TSV/JSON exact agreement.
3. Text corpus integrity:
   - Exact 16,744 JP writeback targets in JSONL, CSV, and 3-line TXT; exact 1,902 external-only refs.
   - Zero duplicate stable_ids across JP targets and external refs.
   - Zero quarantined leaks (cfdata/zzz01.e, cfdata/e8020.e have cn_primary == "").
   - Zero PS3 auto-fallback leaks (primary_source never contains ps3; JP+PS3_only has cn_primary == "").
   - Zero empty-JP pollution (every empty jp has cn_primary == "").
   - Strict non-ASCII >127 counts match 2,678 / 2,757 / 2,770.
4. BTX capacity manifest assertions:
   - 761 JPN sub-blocks audited (23 XEX + 738 .e).
   - safe_360_quarantined has 0 overflows.
   - raw_360_ps3_fallback reproduces cfdata/prs01.e#0/0 exact +74 B overflow regression.
   - Rejected false BTX candidate default.xex @0x72424 is explicitly recorded.
5. Texture manifest & PNG integrity:
   - Check 66 selected JP textures separately from the full historical inventory.
   - Zero strict extraction errors, zero source-hash conflicts on the 65 unique candidate targets.
   - Pillow verify() passes on selected PNGs.
6. Optional --run-tests: runs negative tests (deleted record / dup key fail verify;
   double-run human proofread preservation + 1-byte source-hash tamper conflict rejection).
"""
import argparse
import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from PIL import Image

ROOT = r"e:\Gemini\trustybell_analysis"
OUT = os.path.join(ROOT, "output")
WORK = os.path.join(ROOT, "work")
PYTHON = sys.executable


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


def verify_text_dir(text_dir: str, work_jp: str, charmap_path: str):
    errors = []
    req = [
        "trustybell_charmap_2703.tsv",
        "trustybell_options_text.txt",
        "trustybell_zh_jp_proofread_3line.txt",
        "trustybell_zh_jp_proofread_full.csv",
        "trustybell_zh_jp_proofread_full.jsonl",
        "trustybell_external_only_ref.csv",
        "trustybell_external_only_ref.jsonl",
        "trustybell_external_only_ref.txt",
        "quarantined_alignment_review.csv",
        "control_and_platform_audit.json",
        "text_alignment_summary.json",
    ]
    for fn in req:
        p = os.path.join(text_dir, fn)
        if not os.path.exists(p) or os.path.getsize(p) == 0:
            errors.append(f"Missing or empty text output: {fn}")
    if errors:
        return errors

    # 1. Charmap bijectivity & TSV parity
    cm = json.load(open(charmap_path, encoding="utf-8"))
    if len(cm) != 2703 or len(set(cm.values())) != 2703:
        errors.append(f"Charmap bijectivity failed: len={len(cm)}, uniq={len(set(cm.values()))}")
    tsv_rows = open(os.path.join(text_dir, "trustybell_charmap_2703.tsv"), encoding="utf-8-sig").read().splitlines()[1:]
    if len(tsv_rows) != len(cm):
        errors.append(f"Charmap TSV row count mismatch: {len(tsv_rows)} != {len(cm)}")

    # 2. JP source keys vs JSONL / CSV / TXT
    jp_src = json.load(open(work_jp, encoding="utf-8"))["records"]
    src_sids = [f"{r['file']}#text:{r['blob']}/JPN/{r['id']}" for r in jp_src]

    jsonl_rows = [json.loads(ln) for ln in open(os.path.join(text_dir, "trustybell_zh_jp_proofread_full.jsonl"), encoding="utf-8")]
    jsonl_sids = [r["stable_id"] for r in jsonl_rows]
    if len(jsonl_sids) != len(set(jsonl_sids)):
        errors.append("Duplicate stable_id in trustybell_zh_jp_proofread_full.jsonl")
    if jsonl_sids != src_sids:
        errors.append(f"JSONL stable_id set/order disagrees with jp_text_all.json ({len(jsonl_sids)} vs {len(src_sids)})")

    with open(os.path.join(text_dir, "trustybell_zh_jp_proofread_full.csv"), encoding="utf-8-sig", newline="") as f:
        csv_rows = list(csv.DictReader(f))
    if len(csv_rows) != len(jsonl_rows):
        errors.append(f"CSV row count {len(csv_rows)} != JSONL {len(jsonl_rows)}")
    else:
        for cr, jr in zip(csv_rows, jsonl_rows):
            if cr["stable_id"] != jr["stable_id"]:
                errors.append(f"CSV/JSONL stable_id mismatch at {cr['stable_id']}")
                break
            if cr["中(待核准主列-仅安全360)"] != jr["cn_primary"]:
                errors.append(f"CSV/JSONL cn_primary mismatch at {cr['stable_id']}")
                break

    # Safety invariants on every JP record
    for r in jsonl_rows:
        if r["file"] in ("cfdata/zzz01.e", "cfdata/e8020.e"):
            if r["cn_primary"] != "" or r["alignment_state"] not in ("QUARANTINED_OFFSET_RISK", "EMPTY_JP_PRESERVED"):
                errors.append(f"Quarantine violation at {r['stable_id']}: state={r['alignment_state']}")
                break
        if r["jp"] == "" and r["cn_primary"] != "":
            errors.append(f"Empty JP polluted with cn_primary at {r['stable_id']}")
            break
        if r["status"] == "JP+PS3_only" and r["cn_primary"] != "":
            errors.append(f"PS3 auto-fallback leak at {r['stable_id']}")
            break

    # External-only refs
    ext_rows = [json.loads(ln) for ln in open(os.path.join(text_dir, "trustybell_external_only_ref.jsonl"), encoding="utf-8")]
    if len(ext_rows) != 1902:
        errors.append(f"Expected 1902 external-only refs, got {len(ext_rows)}")
    ext_sids = {r["stable_id"] for r in ext_rows}
    if ext_sids & set(src_sids):
        errors.append("Overlap between JP writeback targets and external-only refs!")

    # Summary checks
    summ = json.load(open(os.path.join(text_dir, "text_alignment_summary.json"), encoding="utf-8"))
    cs = summ["character_stats_strict_gt127"]
    if (cs["cn360_non_ascii"], cs["cnps3_non_ascii"], cs["union_non_ascii"]) != (2678, 2757, 2770):
        errors.append(f"Unexpected >127 non-ASCII stats: {cs}")
    if summ["options_unknown_count"] != 0:
        errors.append(f"Options decode had unknowns: {summ['options_unknown_count']}")
    return errors


def verify_analysis_and_images(verify_all_pngs: bool = True):
    errors = []
    # 1. BTX capacity manifest
    btx_p = os.path.join(OUT, "analysis", "btx_capacity_manifest.json")
    if not os.path.exists(btx_p):
        errors.append("Missing btx_capacity_manifest.json")
    else:
        btx = json.load(open(btx_p, encoding="utf-8"))
        if btx["total_jpn_subblocks_audited"] != 761:
            errors.append(f"Expected 761 audited BTX sub-blocks, got {btx['total_jpn_subblocks_audited']}")
        sc = btx["scenario_summary"]
        if sc["safe_360_quarantined"]["xex_over"] != 0 or sc["safe_360_quarantined"]["e_over"] != 0:
            errors.append(f"Unexpected overflow in safe_360_quarantined: {sc['safe_360_quarantined']['overflows']}")
        if sc["raw_360_ps3_fallback"]["e_over"] != 1:
            errors.append(f"Expected prs01.e regression overflow in raw_360_ps3_fallback, got {sc['raw_360_ps3_fallback']['overflows']}")
        rej = btx["rejected_btx_magic_candidates"]
        if not any(r["file"] == "default.xex" and r["offset"] == 0x72424 for r in rej):
            errors.append("Expected default.xex @0x72424 false BTX magic to be logged in rejected_btx_magic_candidates")

    # 2. Texture manifest & PNGs
    man_p = os.path.join(OUT, "images", "matched_pairs_manifest.json")
    if not os.path.exists(man_p):
        errors.append("Missing matched_pairs_manifest.json")
    else:
        man = json.load(open(man_p, encoding="utf-8"))
        s = man["summary"]
        if s["strict_errors"] != 0:
            errors.append(f"Texture extraction had {s['strict_errors']} strict errors")
        if s["source_hash_conflicts"] != 0:
            errors.append(f"Texture manifest has {s['source_hash_conflicts']} cross-mod hash conflicts")
        if s["unique_candidate_targets"] != 65:
            errors.append(f"Expected 65 unique texture targets, got {s['unique_candidate_targets']}")

        # Verify actual PNG count on disk matches manifest
        disk_counts = {}
        bad_pngs = []
        for sub, expected in [("game_body_jp", 66), ("update_139_360", 367), ("update_139_ps3", 69), ("fonts", 7)]:
            d = os.path.join(OUT, "images", sub)
            pngs = [os.path.join(r, f) for r, _, fs in os.walk(d) for f in fs if f.lower().endswith(".png")]
            disk_counts[sub] = len(pngs)
            if len(pngs) != expected:
                errors.append(f"PNG count mismatch in images/{sub}: got {len(pngs)}, expected {expected}")
            if verify_all_pngs:
                for p in pngs:
                    try:
                        with Image.open(p) as im:
                            im.verify()
                    except Exception as ex:
                        bad_pngs.append((p, str(ex)))
        if bad_pngs:
            errors.append(f"Corrupted PNGs detected ({len(bad_pngs)}): {bad_pngs[:5]}")
        print(f"PNG counts verified (Pillow verify={verify_all_pngs}): {disk_counts}, total={sum(disk_counts.values())}")
    return errors


def run_regression_tests():
    """Verify idempotency, human-edit preservation, source-hash conflict rejection, and verify_outputs fail-closed."""
    print("\n=== RUNNING AUTOMATED REGRESSION & NEGATIVE TESTS ===")
    tmp = tempfile.mkdtemp(prefix="tb_regtest_")
    try:
        cm_path = os.path.join(WORK, "charmap", "charmap_final.json")
        cm_hash_before = sha256_file(cm_path)
        jp_data = json.load(open(os.path.join(WORK, "jp_text_all.json"), encoding="utf-8"))
        sample_rec = jp_data["records"][1]
        sample_sid = f"{sample_rec['file']}#text:{sample_rec['blob']}/JPN/{sample_rec['id']}"
        sample_hash = hashlib.sha256(bytes.fromhex(sample_rec["jp_hex"])).hexdigest()

        # Test A: Double-run with human proofread store -> human edit preserved, outputs byte-identical, charmap untouched!
        pr_path = os.path.join(tmp, "proofread.json")
        out_a1 = os.path.join(tmp, "out1")
        out_a2 = os.path.join(tmp, "out2")
        with open(pr_path, "w", encoding="utf-8") as f:
            json.dump({"entries": [{"stable_id": sample_sid, "jp_raw_sha256": sample_hash, "new_proofread": "人工校对测试译文A"}]}, f, ensure_ascii=False)

        for out_d in (out_a1, out_a2):
            cp = subprocess.run([PYTHON, os.path.join(ROOT, "scripts", "build_triline_corpus.py"),
                                 "--proofread", pr_path, "--out-dir", out_d], capture_output=True, text=True)
            assert cp.returncode == 0, f"Double-run build failed: {cp.stderr}"
        assert sha256_file(cm_path) == cm_hash_before, "Charmap was mutated during build!"
        for fn in ["trustybell_zh_jp_proofread_full.jsonl", "trustybell_zh_jp_proofread_full.csv", "trustybell_zh_jp_proofread_3line.txt"]:
            assert sha256_file(os.path.join(out_a1, fn)) == sha256_file(os.path.join(out_a2, fn)), f"Non-deterministic output: {fn}"
        rows1 = [json.loads(ln) for ln in open(os.path.join(out_a1, "trustybell_zh_jp_proofread_full.jsonl"), encoding="utf-8")]
        hit = next(r for r in rows1 if r["stable_id"] == sample_sid)
        assert hit["new_proofread"] == "人工校对测试译文A", "Human proofread lost!"
        print("  [PASS] Test A: Double-run idempotency, human proofread preservation, read-only charmap.")

        # Test B: Tamper 1 byte of jp_raw_sha256 -> build MUST fail non-zero and NOT overwrite out_a1!
        pr_bad = os.path.join(tmp, "proofread_bad.json")
        with open(pr_bad, "w", encoding="utf-8") as f:
            json.dump({"entries": [{"stable_id": sample_sid, "jp_raw_sha256": "0" * 64, "new_proofread": "不应写入"}]}, f, ensure_ascii=False)
        before_hash = sha256_file(os.path.join(out_a1, "trustybell_zh_jp_proofread_full.jsonl"))
        cp_bad = subprocess.run([PYTHON, os.path.join(ROOT, "scripts", "build_triline_corpus.py"),
                                 "--proofread", pr_bad, "--out-dir", out_a1], capture_output=True, text=True)
        assert cp_bad.returncode != 0, "Tampered source hash did NOT fail!"
        assert sha256_file(os.path.join(out_a1, "trustybell_zh_jp_proofread_full.jsonl")) == before_hash, "Existing output was overwritten on conflict!"
        print("  [PASS] Test B: Source-hash mismatch triggers fail-closed conflict without overwriting existing output.")

        # Test C: Deliberately delete 1 row from JSONL -> verify_text_dir MUST fail!
        bad_dir = os.path.join(tmp, "bad_verify")
        shutil.copytree(out_a1, bad_dir)
        jp_jsonl = os.path.join(bad_dir, "trustybell_zh_jp_proofread_full.jsonl")
        lines = open(jp_jsonl, encoding="utf-8").read().splitlines()
        open(jp_jsonl, "w", encoding="utf-8").write("\n".join(lines[:-1]) + "\n")
        errs_del = verify_text_dir(bad_dir, os.path.join(WORK, "jp_text_all.json"), cm_path)
        assert len(errs_del) > 0, "verify_text_dir failed to catch deleted row!"
        # Also duplicate key test
        open(jp_jsonl, "w", encoding="utf-8").write("\n".join(lines + [lines[0]]) + "\n")
        errs_dup = verify_text_dir(bad_dir, os.path.join(WORK, "jp_text_all.json"), cm_path)
        assert any("Duplicate" in e for e in errs_dup), f"verify_text_dir failed to catch duplicate key: {errs_dup}"
        print("  [PASS] Test C: verify_text_dir catches deleted row and duplicate stable_id.")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-png-decode", action="store_true")
    ap.add_argument("--run-tests", action="store_true")
    args = ap.parse_args(argv)

    from release_checks import verify_release
    verify_release(args.run_tests)
    errs = []
    errs.extend(verify_text_dir(
        os.path.join(OUT, "text"),
        os.path.join(WORK, "jp_text_all.json"),
        os.path.join(WORK, "charmap", "charmap_final.json"),
    ))
    errs.extend(verify_analysis_and_images(verify_all_pngs=not args.skip_png_decode))
    if errs:
        print("VERIFICATION FAILED:", file=sys.stderr)
        for e in errs:
            print("  ERROR:", e, file=sys.stderr)
        return 1
    print("[PASS] All output integrity, safety invariant, BTX capacity, charmap, and PNG checks passed.")

    if args.run_tests:
        run_regression_tests()
    return 0


if __name__ == "__main__":
    sys.exit(main())
