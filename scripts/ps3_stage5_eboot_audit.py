"""Stage 5: Complete PS3 EBOOT.elf audit (BTX alignment, Mode A capacity, 12-char name table,
external Shift-JIS strings, status UI width table, and scetool re-sign round-trip verification)."""
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
from collections import Counter, defaultdict

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from btx_strict import scan_btx_strict
from build_charmap_and_audit_text import encode_text_to_bytes

ELF_PATH = r"e:\Gemini\trustybell_analysis\work\ps3_audit\EBOOT.elf"
X360_JP_ALL = r"e:\Gemini\trustybell_analysis\work\jp_text_all.json"
X360_FINAL_ZH = r"e:\Gemini\trustybell_analysis\output\porting_audit\release_proofread.json"
X360_UI103 = r"e:\Gemini\trustybell_analysis\output\porting_audit\ui103.json"
CHARMAP_JSON = r"e:\Gemini\trustybell_analysis\output\font_rebuild\new_charmap.json"
EXT_REF_JSONL = r"e:\Gemini\trustybell_analysis\output\text\trustybell_external_only_ref.jsonl"
SCETOOL_DIR = r"e:\Gemini\trustybell_analysis\work\ps3_tools\trueancestor\TrueAncestor_PKG_Repacker_2.10"
SCETOOL_EXE = os.path.join(SCETOOL_DIR, "tool", "scetool.exe")
OUT_JSON = r"e:\Gemini\trustybell_analysis\work\ps3_audit\ps3_eboot_audit.json"
OUT_EBOOT_TEXT = r"e:\Gemini\trustybell_analysis\work\ps3_audit\ps3_eboot_btx_all.json"

CTRL_RE = re.compile(r"<[^>]+>")


def strip_ctrl(s: str) -> str:
    return CTRL_RE.sub("", s).replace("\\n", "\n")


def norm_loose(s: str) -> str:
    return re.sub(r"[\s\u3000、。，．・！？…ー―－「」『』（）\(\)\.!\?~～]", "", strip_ctrl(s))


def decode_sjis(b: bytes) -> str:
    return b.decode("cp932", errors="replace").replace("\n", "\\n")


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def main():
    elf = open(ELF_PATH, "rb").read()
    elf_sha = sha256_bytes(elf)
    print(f"=== PS3 EBOOT.elf LOADED: {len(elf):,} B | SHA-256: {elf_sha[:16]}... ===")

    # Load Xbox 360 default.xex corpus + final v1.0.4c translations (including ui103 overrides!)
    x360_recs = [r for r in json.load(open(X360_JP_ALL, encoding="utf-8"))["records"] if r["file"].lower() == "default.xex"]
    zh_by_key = {}
    for e in json.load(open(X360_FINAL_ZH, encoding="utf-8"))["entries"]:
        sid = e["stable_id"]
        fn_part, rest = sid.split("#text:")
        if fn_part.lower() != "default.xex":
            continue
        b_part, _, id_part = rest.split("/")
        zh_by_key[(int(b_part), int(id_part))] = e["new_proofread"]

    # Overlay v1.0.3/1.0.4b UI updates if recorded in ui103.json
    if os.path.isfile(X360_UI103):
        ui103 = json.load(open(X360_UI103, encoding="utf-8"))
        for row in ui103.get("btx_edits", []):
            if isinstance(row, list) and len(row) >= 4 and isinstance(row[0], int):
                zh_by_key[(row[0], int(row[1]))] = row[3]

    codes = {v["char"]: int(k, 16) for k, v in json.load(open(CHARMAP_JSON, encoding="utf-8"))["code_to_entry"].items()}

    # Load 1.39 PS3 external ref for default.xex
    ext_ref = {}
    with open(EXT_REF_JSONL, encoding="utf-8") as f:
        for line in f:
            o = json.loads(line)
            if o.get("file", "").lower() == "default.xex" and o.get("cn_ps3"):
                ext_ref[(o["blob"], o["id"])] = o["cn_ps3"]

    # Build Xbox 360 default.xex lookup tables
    x_by_key = {(r["blob"], r["id"]): r for r in x360_recs}
    x_by_blob_raw = defaultdict(list)
    x_by_blob_vis = defaultdict(list)
    x_glob_raw = {}
    x_glob_vis = {}
    x_glob_loose = {}
    for r in x360_recs:
        k = (r["blob"], r["id"])
        jp = r["jp_text"]
        vis = strip_ctrl(jp)
        ls = norm_loose(jp)
        zh = zh_by_key.get(k, jp)
        x_by_blob_raw[(r["blob"], jp)].append((k, zh))
        x_by_blob_vis[(r["blob"], vis)].append((k, zh))
        x_glob_raw.setdefault(jp, (k, zh))
        x_glob_vis.setdefault(vis, (k, zh))
        if ls:
            x_glob_loose.setdefault(ls, (k, zh))

    # 1. Scan ALL BTX blobs in PS3 EBOOT.elf!
    blobs, rejected = scan_btx_strict(elf)
    print(f"\n=== 1. PS3 EBOOT.elf BTX SCAN ===")
    print(f"Valid BTX blobs: {len(blobs)} (Xbox 360 had 23) | Rejected candidates: {len(rejected)}")
    for rj in rejected[:5]:
        print(f"  Rejected @ {rj['offset_hex']}: {rj['reason']}")

    blob_summaries = []
    all_ps3_records = []
    align_counts = Counter()
    unaligned_cjk = []
    mode_a_fit = 0
    mode_a_overflow = []
    enc_errors = 0
    ps3_btn_hits = Counter()

    for bi, b in enumerate(blobs):
        jp_blk = b["subblocks"].get("JPN ")
        if not jp_blk:
            continue
        entries = jp_blk["entries"]
        cjk_n = 0
        matched_n = 0
        unmatched_n = 0
        sample_unmatched = []
        sample_head = []

        # Simulate Mode A (strict sequential no-dedup AND dedup)
        seq_bytes = 0
        dedup_seen = set()
        dedup_bytes = 0

        for rid, raw_b in entries.items():
            jp = decode_sjis(raw_b)
            vis = strip_ctrl(jp)
            has_cjk = bool(re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", vis))
            if len(sample_head) < 3 and vis.strip():
                sample_head.append(f"#{rid}:{vis[:24]}")
            for sym in ("○", "×", "△", "□", "Ｌ１", "Ｒ１", "Ｌ２", "Ｒ２", "Ｌ３", "Ｒ３", "ＳＴＡＲＴ", "ＳＥＬＥＣＴ"):
                if sym in vis:
                    ps3_btn_hits[sym] += 1

            status = "NON_CJK"
            zh_use = None
            if has_cjk:
                cjk_n += 1
                k = (bi, rid)
                ls = norm_loose(jp)
                if k in x_by_key and x_by_key[k]["jp_text"] == jp:
                    status = "EXACT_KEY_RAW"
                    zh_use = zh_by_key.get(k, jp)
                elif k in x_by_key and strip_ctrl(x_by_key[k]["jp_text"]) == vis:
                    status = "EXACT_KEY_VIS"
                    zh_use = zh_by_key.get(k, jp)
                elif (bi, jp) in x_by_blob_raw:
                    status = "SHIFTED_SAME_BLOB_RAW"
                    zh_use = x_by_blob_raw[(bi, jp)][0][1]
                elif (bi, vis) in x_by_blob_vis:
                    status = "SHIFTED_SAME_BLOB_VIS"
                    zh_use = x_by_blob_vis[(bi, vis)][0][1]
                elif jp in x_glob_raw:
                    status = "GLOBAL_XEX_RAW"
                    zh_use = x_glob_raw[jp][1]
                elif vis in x_glob_vis:
                    status = "GLOBAL_XEX_VIS"
                    zh_use = x_glob_vis[vis][1]
                elif ls and ls in x_glob_loose:
                    status = "LOOSE_NORM"
                    zh_use = x_glob_loose[ls][1]
                else:
                    status = "PS3_NEW_OR_EDITED"

                if status != "PS3_NEW_OR_EDITED":
                    matched_n += 1
                else:
                    unmatched_n += 1
                    rec_u = {"blob": bi, "id": rid, "jp": jp, "vis": vis, "ext_ref": ext_ref.get((bi, rid), "")}
                    unaligned_cjk.append(rec_u)
                    if len(sample_unmatched) < 5:
                        sample_unmatched.append(f"#{rid}:{vis[:36]}")
            align_counts[status] += 1
            all_ps3_records.append({"blob": bi, "id": rid, "jp": jp, "status": status})

            # Byte budget check
            if zh_use is not None and zh_use != jp:
                try:
                    eb = encode_text_to_bytes(zh_use, codes)
                except Exception:
                    enc_errors += 1
                    eb = raw_b
            else:
                eb = raw_b
            seq_bytes += len(eb) + 1
            if eb not in dedup_seen:
                dedup_seen.add(eb)
                dedup_bytes += len(eb) + 1

        cap = jp_blk["avail_pool_bytes"]
        fits_seq = seq_bytes <= cap
        fits_dedup = dedup_bytes <= cap
        if fits_seq:
            mode_a_fit += 1
        else:
            mode_a_overflow.append({"blob": bi, "offset": hex(b["offset"]), "cap": cap, "seq_bytes": seq_bytes, "dedup_bytes": dedup_bytes, "delta_seq": seq_bytes - cap, "delta_dedup": dedup_bytes - cap, "nlangs": b["nlangs"]})

        bs = {
            "blob": bi,
            "offset_hex": hex(b["offset"]),
            "va_hex": hex(b["offset"] + 0x10000),
            "size": b["size"],
            "nlangs": b["nlangs"],
            "field_0c": jp_blk["field_0c"],
            "entries": len(entries),
            "cjk": cjk_n,
            "aligned": matched_n,
            "unaligned": unmatched_n,
            "avail_pool": cap,
            "seq_bytes": seq_bytes,
            "fits_seq": fits_seq,
            "sample_head": sample_head,
            "sample_unmatched": sample_unmatched,
        }
        blob_summaries.append(bs)
        print(f"  Blob {bi:2d} @ {bs['offset_hex']:>8s} (VA {bs['va_hex']:>8s}) langs={b['nlangs']} f0c={jp_blk['field_0c']:3d} | total={len(entries):4d} cjk={cjk_n:4d} aligned={matched_n:4d} new={unmatched_n:3d} | pool={seq_bytes:5d}/{cap:5d} ({'OK' if fits_seq else 'OVER'}) | {sample_head[:2]}")

    total_cjk = sum(v for k, v in align_counts.items() if k != "NON_CJK")
    total_aligned = total_cjk - align_counts["PS3_NEW_OR_EDITED"]
    uniq_unaligned = {u["vis"] for u in unaligned_cjk}
    uniq_chars = sum(len(s) for s in uniq_unaligned)
    ext_ref_hits = sum(1 for u in unaligned_cjk if u["ext_ref"])
    print(f"\nEBOOT BTX TOTALS: {total_cjk} CJK strings | Aligned: {total_aligned} ({total_aligned*100/max(1,total_cjk):.2f}%) | PS3 New/Edited: {len(unaligned_cjk)} (Unique: {len(uniq_unaligned)}, ~{uniq_chars:,} chars)")
    print(f"Alignment breakdown: {dict(align_counts)}")
    print(f"Mode A strict-sequential fit: {mode_a_fit}/{len(blob_summaries)} | overflows: {mode_a_overflow} | enc_errors={enc_errors}")
    print(f"1.39 PS3 ref exact hits on unaligned EBOOT strings: {ext_ref_hits}/{len(unaligned_cjk)}")
    print(f"PS3 button symbols in EBOOT BTX: {dict(ps3_btn_hits)}")

    # 2. Locate PS3 12-character name table & non-BTX external Shift-JIS strings!
    print("\n=== 2. NON-BTX CHARACTER NAME TABLE & EXTERNAL SHIFT-JIS SCAN ===")
    btx_ranges = [(b["offset"], b["offset"] + b["size"]) for b in blobs]
    def in_btx(off):
        for s, e in btx_ranges:
            if s <= off < e:
                return True
        return False

    char_names = ["ポルカ", "アレグレット", "ショパン", "ビート", "ビオラ", "サルサ", "マーチ", "ジルバ", "クラベス", "ファルセット", "クレッシェンド", "セレナーデ"]
    name_hits = {}
    for nm in char_names:
        pat = nm.encode("cp932") + b"\x00"
        offs = []
        p = 0
        while True:
            idx = elf.find(pat, p)
            if idx < 0:
                break
            if not in_btx(idx):
                offs.append(hex(idx))
            p = idx + 1
        name_hits[nm] = offs
        print(f"  Non-BTX {nm:8s}: {offs[:10]}")

    # Inspect clusters around the first non-BTX hit of クレッシェンド and ポルカ!
    cluster_dumps = {}
    for probe in ("クレッシェンド", "ポルカ"):
        for hx in name_hits.get(probe, [])[:3]:
            off = int(hx, 16)
            # Dump neighboring NUL-terminated SJIS strings within [-0x120, +0x180]
            s0 = max(0, off - 0x120)
            s1 = min(len(elf), off + 0x180)
            chunk = elf[s0:s1]
            # Find printable SJIS runs
            strs = []
            for m in re.finditer(rb"[\x81-\x9f\xe0-\xfc][\x40-\x7e\x80-\xfc](?:[\x20-\x7e]|[\x81-\x9f\xe0-\xfc][\x40-\x7e\x80-\xfc])*", chunk):
                try:
                    t = m.group(0).decode("cp932")
                    strs.append((hex(s0 + m.start()), len(m.group(0)), t))
                except Exception:
                    pass
            cluster_dumps[f"{probe}@{hx}"] = strs
            if len(strs) >= 4:
                print(f"  [CLUSTER {probe} @ {hx} (VA {hex(off+0x10000)})]: {strs[:16]}")

    # Count total non-BTX Japanese Shift-JIS strings in .rodata / .data
    non_btx_jp = []
    # Scan LOAD 0 rodata (0x3FC594..0x50E780) and LOAD 1 data (0x510000..0x782F00)
    for seg_name, seg_s, seg_e in [("rodata", 0x3FC594, 0x50E780), ("data", 0x510000, 0x782F00)]:
        pos = seg_s
        while pos < seg_e:
            end = elf.find(b"\x00", pos, seg_e)
            if end < 0:
                break
            if end - pos >= 4 and not in_btx(pos):
                raw = elf[pos:end]
                try:
                    s = raw.decode("cp932")
                    if re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", s) and not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", s):
                        # Filter out random binary false positives: require >=60% valid JP/ASCII printable
                        good = sum(1 for ch in s if ("\u3040" <= ch <= "\u30ff" or "\u4e00" <= ch <= "\u9fff" or " " <= ch <= "~" or ch in "\n\u3000、。・！？「」『』（）…ー－～％＋－："))
                        if good == len(s) and len(s) >= 2:
                            non_btx_jp.append({"seg": seg_name, "off": hex(pos), "va": hex(pos + 0x10000), "len": len(raw), "text": s})
                except Exception:
                    pass
            pos = end + 1
    print(f"  Total clean non-BTX Shift-JIS strings in .rodata/.data: {len(non_btx_jp)}")
    print(f"  Samples: {[(x['off'], x['text'][:24]) for x in non_btx_jp[:15]]}")

    # 3. Search for Status UI layout row (in Xbox 360 @ 0x2E57C: 10 big-endian u32s containing ID 55 width=40 & ID 57/58 width=120!)
    #    Let's search for big-endian 10-int rows with ID=55 (0x37) or consecutive IDs 51,55,57,58 or 47,48,49!
    print("\n=== 3. STATUS UI LAYOUT TABLE PROBE ===")
    # On 360: ID 55 had width 40, font 40; ID 57/58 had width 120. Look for big-endian (55, ..., 40) near (57, ..., 120) or (47, ..., 48, ..., 49)!
    # Check 40-byte stride (10 x u32) where field[0] or field[k] is 55, 57, 58!
    layout_hits = []
    # Pattern: look for 0x00000037 (55) followed within 160 bytes by 0x00000039 (57) and 0x0000003A (58), each accompanied by 40 (0x28) or 120 (0x78)
    pat55 = struct.pack(">I", 55)
    p = 0
    while True:
        idx = elf.find(pat55, p)
        if idx < 0:
            break
        if idx % 4 == 0 and idx + 160 <= len(elf) and not in_btx(idx):
            vals = struct.unpack_from(">40I", elf, idx)
            # Check if 57 and 58 appear at stride 10 (i.e. vals[10]==57 or vals[20]==57) or stride 8/9/11/12
            for st in (8, 9, 10, 11, 12):
                if st * 2 < 40 and vals[st] == 57 and vals[st * 2] == 58:
                    layout_hits.append({"off": hex(idx), "va": hex(idx + 0x10000), "stride_u32": st, "row55": list(vals[:st]), "row57": list(vals[st:st*2]), "row58": list(vals[st*2:st*3])})
                elif st * 3 < 40 and vals[st] == 56 and vals[st * 2] == 57 and vals[st * 3] == 58:
                    layout_hits.append({"off": hex(idx), "va": hex(idx + 0x10000), "stride_u32": st, "row55": list(vals[:st]), "row57": list(vals[st*2:st*3]), "row58": list(vals[st*3:st*4])})
        p = idx + 4
    print(f"  Status layout table candidates (IDs 55/57/58): {len(layout_hits)}")
    for lh in layout_hits[:5]:
        print(f"    @ {lh['off']} (VA {lh['va']}, stride={lh['stride_u32']}): row55={lh['row55']} | row57={lh['row57']} | row58={lh['row58']}")

    # 4. SCETOOL RE-SIGN ROUND-TRIP POC!
    #    Re-encrypt EBOOT.elf -> EBOOT_resign_test.BIN, then decrypt -> EBOOT_roundtrip.elf, assert SHA-256 == EBOOT.elf!
    print("\n=== 4. SCETOOL RE-SIGN & RE-DECRYPT ROUND-TRIP POC ===")
    resign_bin = r"e:\Gemini\trustybell_analysis\work\ps3_audit\EBOOT_resign_test.BIN"
    roundtrip_elf = r"e:\Gemini\trustybell_analysis\work\ps3_audit\EBOOT_roundtrip.elf"
    enc_cmd = [
        SCETOOL_EXE,
        "--sce-type=SELF",
        "--compress-data=FALSE",
        "--skip-sections=FALSE",
        "--key-revision=01",
        "--self-auth-id=1010000001000003",
        "--self-vendor-id=01000002",
        "--self-type=APP",
        "--self-app-version=0001000000000000",
        "--self-fw-version=0002004100000000",
        "--self-add-shdrs=TRUE",
        "--self-ctrl-flags=0000000000000000000000000000000000000000000000000000000000000000",
        "--self-cap-flags=00000000000000000000000000000000000000000000003B0000000100040000",
        "--encrypt", ELF_PATH, resign_bin,
    ]
    r1 = subprocess.run(enc_cmd, cwd=SCETOOL_DIR, capture_output=True, text=True, encoding="utf-8", errors="replace")
    print(f"  scetool --encrypt rc={r1.returncode} | out={r1.stdout.strip()} {r1.stderr.strip()}")
    resign_ok = False
    if r1.returncode == 0 and os.path.isfile(resign_bin):
        r2 = subprocess.run([SCETOOL_EXE, "-d", resign_bin, roundtrip_elf], cwd=SCETOOL_DIR, capture_output=True, text=True, encoding="utf-8", errors="replace")
        print(f"  scetool -d roundtrip rc={r2.returncode} | out={r2.stdout.strip()} {r2.stderr.strip()}")
        if r2.returncode == 0 and os.path.isfile(roundtrip_elf):
            rt_sha = sha256_bytes(open(roundtrip_elf, "rb").read())
            resign_ok = (rt_sha == elf_sha)
            print(f"  ROUND-TRIP ELF SHA-256 EXACT MATCH: {resign_ok} (resigned BIN={os.path.getsize(resign_bin):,} B)")

    out = {
        "elf_size": len(elf),
        "elf_sha256": elf_sha,
        "btx_blob_count": len(blobs),
        "btx_rejected_count": len(rejected),
        "btx_totals": {
            "total_cjk": total_cjk,
            "aligned": total_aligned,
            "aligned_pct": round(total_aligned * 100 / max(1, total_cjk), 2),
            "unaligned": len(unaligned_cjk),
            "unique_unaligned": len(uniq_unaligned),
            "unique_unaligned_chars": uniq_chars,
            "ext_139_ref_hits": ext_ref_hits,
            "breakdown": dict(align_counts),
            "ps3_btn_hits": dict(ps3_btn_hits),
        },
        "mode_a_seq_fit": mode_a_fit,
        "mode_a_overflows": mode_a_overflow,
        "enc_errors": enc_errors,
        "blob_summaries": blob_summaries,
        "unaligned_samples_by_blob": {
            str(b["blob"]): b["sample_unmatched"] for b in blob_summaries if b["unaligned"] > 0
        },
        "non_btx_char_name_hits": name_hits,
        "non_btx_char_clusters": cluster_dumps,
        "non_btx_jp_string_count": len(non_btx_jp),
        "non_btx_jp_samples": non_btx_jp[:60],
        "status_layout_candidates": layout_hits,
        "scetool_resign_roundtrip_pass": resign_ok,
    }
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    with open(OUT_EBOOT_TEXT, "w", encoding="utf-8") as f:
        json.dump({"records": all_ps3_records, "unaligned": unaligned_cjk}, f, ensure_ascii=False, indent=2)
    print(f"Saved {OUT_JSON} and {OUT_EBOOT_TEXT}")


if __name__ == "__main__":
    main()
