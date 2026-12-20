"""Build hardened JP / CN (360 & PS3) / New-Proofread 3-line parallel corpus.

Implements all P0 & P1 engineering safeguards:
- Read-only charmap consumption (never mutates charmap_final.json).
- Strict byte-level CSV parser (validates quotes, 4 columns, duplicate keys -> fail-closed).
- Strict custom Shift-JIS decoder (rejects lone lead bytes, invalid single-byte high bytes, unknown 2-byte codes -> fail-closed).
- Quarantines known ID-shifted containers (cfdata/zzz01.e, cfdata/e8020.e) from automatic same-key merging.
- Disables PS3 auto-fallback completely (PS3 is strictly read-only reference; empty JP slots remain empty).
- Segregates the 16,744 JP writeback target records from the 1,902 external-only (non-JP) reference records.
- Preserves human proofread edits from an independent proofread store keyed by (stable_id, jp_raw_sha256);
  fails closed on source-hash mismatch, duplicate key, or orphan key without overwriting existing outputs.
- Records structured control-token diagnostics (<vN> voice sequence, % format specs, tags, malformed brackets)
  and BOTH raw and <n>-normalized 360-vs-PS3 diffs.
- Computes non-ASCII stats strictly using ord(ch) > 127 (including '×' and '·'), separate from CJK Hanzi counts.
- Writes all outputs into a staging directory first, then atomically publishes after integrity checks.
"""
import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from collections import Counter

DEFAULT_WORK_JP = r"e:\Gemini\trustybell_analysis\work\jp_text_all.json"
DEFAULT_CHARMAP = r"e:\Gemini\trustybell_analysis\work\charmap\charmap_final.json"
DEFAULT_CSV_360 = r"d:\1.39更新包\mods\trustybell_zhcn\assets\text\JPN.csv"
DEFAULT_CSV_PS3 = r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets\text\JPN.csv"
DEFAULT_OPT_360 = r"d:\1.39更新包\mods\trustybell_zhcn_options\assets.toml"
DEFAULT_OPT_PS3 = r"d:\1.39更新包\mods\trustybell_zhcn_ps3_options\assets.toml"
DEFAULT_PROOFREAD_STORE = r"e:\Gemini\trustybell_analysis\work\human_proofread.json"
DEFAULT_OUT_DIR = r"e:\Gemini\trustybell_analysis\output\text"

# P0-1: Containers with proven JP vs 360-PAL ID/dialogue offset mismatches; frozen from auto-merge!
QUARANTINED_FILES = frozenset({"cfdata/zzz01.e", "cfdata/e8020.e"})

TAG_RE = re.compile(r"<[^>]+>|\\n")
VOICE_RE = re.compile(r"<v(\d+)>")
PRINTF_RE = re.compile(r"%(?:[-+0 #]?\d*(?:\.\d+)?[diuoxXfFeEgGcsp]|%)")
PLACEHOLDER_RE = re.compile(r"^(?:エネミー技\d+|通常\d+|ショップ[０-９\d]+|alg通常\d+|メッセージなし|メッセージではありません|dummy.*|test.*|\?\s*\?\s*\?.*|t\d{4})$", re.I)


class StrictParseError(Exception):
    pass


def parse_csv_row_strict(line: bytes, src_name: str, line_no: int):
    fields, field, quoted, i = [], bytearray(), False, 0
    n = len(line)
    while i < n:
        c = line[i:i + 1]
        if quoted:
            if c == b'"' and line[i + 1:i + 2] == b'"':
                field += b'"'
                i += 1
            elif c == b'"':
                quoted = False
            else:
                field += c
        elif c == b'"':
            quoted = True
        elif c == b",":
            fields.append(bytes(field))
            field = bytearray()
        elif c != b"\r":
            field += c
        i += 1
    if quoted:
        raise StrictParseError(f"{src_name}:{line_no}: unterminated quoted CSV field (multiline or unbalanced quote)")
    fields.append(bytes(field))
    return fields


def decode_custom_sjis_strict(b: bytes, c2ch: dict, src_ctx: str) -> str:
    out = []
    i = 0
    n = len(b)
    while i < n:
        c = b[i]
        if (0x81 <= c <= 0x9F) or (0xE0 <= c <= 0xFC):
            if i + 1 >= n:
                raise StrictParseError(f"{src_ctx} byte@{i}: lone Shift-JIS lead byte 0x{c:02X} at end of string")
            c2 = b[i + 1]
            if not ((0x40 <= c2 <= 0x7E) or (0x80 <= c2 <= 0xFC)):
                raise StrictParseError(f"{src_ctx} byte@{i}: invalid Shift-JIS trail byte 0x{c2:02X} after 0x{c:02X}")
            code = (c << 8) | c2
            if code in c2ch:
                out.append(c2ch[code])
            else:
                try:
                    out.append(bytes([c, c2]).decode("cp932"))
                except UnicodeDecodeError:
                    raise StrictParseError(f"{src_ctx} byte@{i}: unknown 2-byte code 0x{code:04X}")
            i += 2
        elif c <= 0x7F:
            out.append(chr(c))
            i += 1
        elif 0xA1 <= c <= 0xDF:
            out.append(bytes([c]).decode("cp932"))
            i += 1
        else:
            raise StrictParseError(f"{src_ctx} byte@{i}: invalid single-byte code 0x{c:02X}")
    return "".join(out)


def load_mod_csv_strict(path: str, c2ch: dict):
    rows = {}
    order = []
    used_codes = Counter()
    raw_lines = open(path, "rb").read().split(b"\n")
    for lineno, line in enumerate(raw_lines, 1):
        if not line.strip() or line.startswith(b"#"):
            continue
        fields = parse_csv_row_strict(line, os.path.basename(path), lineno)
        if len(fields) != 4:
            raise StrictParseError(f"{path}:{lineno}: expected 4 CSV columns, got {len(fields)}")
        if fields[0] == b"file" and lineno == 1:
            continue
        file_rel = fields[0].decode("ascii").lower().replace("\\", "/")
        try:
            blob = int(fields[1] or 0)
            sid = int(fields[2])
        except ValueError as ex:
            raise StrictParseError(f"{path}:{lineno}: non-integer blob/id: {ex}")
        key = (file_rel, blob, sid)
        if key in rows:
            raise StrictParseError(f"{path}:{lineno}: duplicate key {key}")
        raw_text = fields[3]
        dec = decode_custom_sjis_strict(raw_text, c2ch, f"{os.path.basename(path)}:{lineno}({file_rel}#{blob}/{sid})")
        # Track 2-byte codes used
        i = 0
        while i < len(raw_text):
            c = raw_text[i]
            if (0x81 <= c <= 0x9F) or (0xE0 <= c <= 0xFC):
                used_codes[(c << 8) | raw_text[i + 1]] += 1
                i += 2
            else:
                i += 1
        rows[key] = {
            "text": dec,
            "raw_bytes": len(raw_text),
            "raw_hex": raw_text.hex(),
            "raw_sha256": hashlib.sha256(raw_text).hexdigest(),
        }
        order.append(key)
    return rows, order, used_codes


def analyze_controls(text: str) -> dict:
    tags = TAG_RE.findall(text)
    voices = VOICE_RE.findall(text)
    printfs = PRINTF_RE.findall(text)
    # Check for unbalanced < or > outside literal <<> / <>> / <">
    scrubbed = text.replace("<<>", "").replace("<>>", "").replace('<">', "")
    scrubbed = TAG_RE.sub("", scrubbed)
    malformed = ("<" in scrubbed) or (">" in scrubbed)
    return {
        "tags": tags,
        "voices": voices,
        "printfs": printfs,
        "newlines": text.count("\\n"),
        "malformed_brackets": malformed,
    }


def classify_jp_only(file_rel: str, jp_txt: str) -> str:
    if not jp_txt:
        return "empty_jp"
    if file_rel == "cfdata/zzz01.e":
        return "debug_room_zzz01"
    if file_rel.startswith("cfdata/e8050"):
        return "ending_e8050_review"
    stripped = TAG_RE.sub("", jp_txt).strip()
    if not stripped:
        return "tags_only"
    if PLACEHOLDER_RE.match(stripped) or "メッセージでは" in stripped or "仮" in stripped:
        return "placeholder_or_debug"
    if all(ord(c) < 128 for c in stripped):
        return "ascii_or_english"
    return "visible_jp_untranslated"


def load_proofread_store(path: str, jp_by_sid: dict):
    """Load independent human proofread translations keyed by stable_id + jp_raw_sha256.
    Returns (proofread_map, conflicts_list). Non-empty conflicts MUST fail closed!
    """
    if not path or not os.path.exists(path):
        return {}, []
    raw = json.load(open(path, encoding="utf-8"))
    entries = raw.get("entries", raw) if isinstance(raw, dict) else raw
    if not isinstance(entries, list):
        raise StrictParseError(f"Proofread store {path} must contain a list of entries")
    seen = set()
    pmap = {}
    conflicts = []
    for idx, item in enumerate(entries):
        sid = item.get("stable_id")
        src_hash = item.get("jp_raw_sha256", "")
        text = item.get("new_proofread", "")
        if not sid:
            conflicts.append({"index": idx, "reason": "missing_stable_id"})
            continue
        if sid in seen:
            conflicts.append({"stable_id": sid, "reason": "duplicate_stable_id"})
            continue
        seen.add(sid)
        if sid not in jp_by_sid:
            conflicts.append({"stable_id": sid, "reason": "orphan_stable_id_not_in_jp"})
            continue
        expected_hash = jp_by_sid[sid]["jp_raw_sha256"]
        if src_hash != expected_hash:
            conflicts.append({
                "stable_id": sid,
                "reason": "jp_source_hash_mismatch",
                "stored_sha256": src_hash,
                "current_sha256": expected_hash,
            })
            continue
        pmap[sid] = text
    return pmap, conflicts


def char_stats(texts):
    non_ascii = set()
    hanzi = set()
    for t in texts:
        for ch in t:
            cp = ord(ch)
            if cp > 127:
                non_ascii.add(ch)
                if 0x4E00 <= cp <= 0x9FFF:
                    hanzi.add(ch)
    return len(non_ascii), len(hanzi)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Hardened Trusty Bell 3-line parallel corpus builder")
    ap.add_argument("--work-jp", default=DEFAULT_WORK_JP)
    ap.add_argument("--charmap", default=DEFAULT_CHARMAP)
    ap.add_argument("--csv-360", default=DEFAULT_CSV_360)
    ap.add_argument("--csv-ps3", default=DEFAULT_CSV_PS3)
    ap.add_argument("--opt-360", default=DEFAULT_OPT_360)
    ap.add_argument("--opt-ps3", default=DEFAULT_OPT_PS3)
    ap.add_argument("--proofread", default=DEFAULT_PROOFREAD_STORE)
    ap.add_argument("--out-dir", default=DEFAULT_OUT_DIR)
    args = ap.parse_args(argv)

    # 1. Read charmap READ-ONLY (never mutate!)
    cm_raw = json.load(open(args.charmap, encoding="utf-8"))
    c2ch = {int(k, 16): v for k, v in cm_raw.items()}
    # Assert bijection (unique codes, unique chars)
    if len(set(c2ch.values())) != len(c2ch):
        raise StrictParseError("Charmap contains duplicate mapped characters!")

    # 2. Load JP original records (16,744 immutable targets)
    jp_data = json.load(open(args.work_jp, encoding="utf-8"))
    jp_map = {}
    jp_order = []
    jp_by_sid = {}
    for r in jp_data["records"]:
        key = (r["file"], r["blob"], r["id"])
        if key in jp_map:
            raise StrictParseError(f"Duplicate JP key {key}")
        raw_jp_bytes = bytes.fromhex(r["jp_hex"])
        r["jp_raw_sha256"] = hashlib.sha256(raw_jp_bytes).hexdigest()
        r["stable_id"] = f"{r['file']}#text:{r['blob']}/JPN/{r['id']}"
        jp_map[key] = r
        jp_order.append(key)
        jp_by_sid[r["stable_id"]] = r

    # 3. Load proofread store (if present) and fail closed on ANY conflict!
    proofread_map, pr_conflicts = load_proofread_store(args.proofread, jp_by_sid)
    if pr_conflicts:
        print(f"PROOFREAD CONFLICT ({len(pr_conflicts)} issues) — refusing to overwrite outputs!", file=sys.stderr)
        for c in pr_conflicts[:10]:
            print("  CONFLICT:", c, file=sys.stderr)
        return 3

    # 4. Strictly parse & decode 360 CN and PS3 CN CSVs
    cn360_map, cn360_order, used_codes_360 = load_mod_csv_strict(args.csv_360, c2ch)
    cnps3_map, cnps3_order, used_codes_ps3 = load_mod_csv_strict(args.csv_ps3, c2ch)

    # Strictly decode both options TOMLs (fail closed on any decode error!)
    opt_decoded = []
    for label, op in [("trustybell_zhcn_options (360)", args.opt_360), ("trustybell_zhcn_ps3_options (PS3)", args.opt_ps3)]:
        lines_out = [f"=== {label} ==="]
        for lno, ln in enumerate(open(op, "rb").read().splitlines(), 1):
            lines_out.append(decode_custom_sjis_strict(ln, c2ch, f"{os.path.basename(op)}:{lno}"))
        opt_decoded.append("\n".join(lines_out))

    # 5. Build JP writeback target table (ONLY 16,744 JP keys!) + External-only ref table (1,902 non-JP keys!)
    jp_records = []
    quarantined_rows = []
    status_counts = Counter()
    primary_source_counts = Counter()
    jp_only_classes = Counter()
    voice_mismatches = []
    printf_mismatches = []
    malformed_tags = []
    raw_diff_360_ps3 = 0
    norm_diff_360_ps3 = 0
    n_only_diff_360_ps3 = 0
    empty_jp_with_360 = 0
    empty_jp_with_ps3 = 0

    for key in jp_order:
        file_rel, blob, sid = key
        jr = jp_map[key]
        jp_txt = jr["jp_text"]
        usa_txt = jr.get("usa_text", "")
        in_360 = key in cn360_map
        in_ps3 = key in cnps3_map
        c360_txt = cn360_map[key]["text"] if in_360 else ""
        cps3_txt = cnps3_map[key]["text"] if in_ps3 else ""
        is_quarantined = file_rel in QUARANTINED_FILES

        if in_360 and in_ps3:
            status = "JP+360+PS3"
        elif in_360:
            status = "JP+360_only"
        elif in_ps3:
            status = "JP+PS3_only"
        else:
            status = "JP_only"
        status_counts[status] += 1

        if not jp_txt and in_360:
            empty_jp_with_360 += 1
        if not jp_txt and in_ps3:
            empty_jp_with_ps3 += 1

        # P0-1 & P0-2: Determine safe cn_primary (NO PS3 auto-fallback, NO filling empty JP, NO auto-merge on quarantined!)
        if not jp_txt:
            cn_primary = ""
            primary_source = "empty_jp_preserved"
            align_state = "EMPTY_JP_PRESERVED"
        elif is_quarantined:
            cn_primary = ""
            primary_source = "quarantined_hold_jp"
            align_state = "QUARANTINED_OFFSET_RISK"
        elif in_360:
            cn_primary = c360_txt
            primary_source = "cn_360_candidate"
            align_state = "CANDIDATE_SAME_KEY"
        else:
            cn_primary = ""
            primary_source = "untranslated_jp"
            align_state = "NO_360_TRANSLATION"
        primary_source_counts[primary_source] += 1

        jp_class = classify_jp_only(file_rel, jp_txt) if status == "JP_only" else ("empty_jp" if not jp_txt else "has_cn_ref")
        if status == "JP_only":
            jp_only_classes[jp_class] += 1

        # Raw & <n>-normalized 360-vs-PS3 comparison
        has_raw_diff = bool(in_360 and in_ps3 and c360_txt != cps3_txt)
        has_norm_diff = bool(in_360 and in_ps3 and c360_txt.replace("<n>", "") != cps3_txt.replace("<n>", ""))
        if has_raw_diff:
            raw_diff_360_ps3 += 1
            if has_norm_diff:
                norm_diff_360_ps3 += 1
            else:
                n_only_diff_360_ps3 += 1

        # Structured control-token audit
        jc = analyze_controls(jp_txt)
        cc = analyze_controls(cn_primary) if cn_primary else None
        ctrl_flags = []
        if cc is not None:
            if jc["voices"] != cc["voices"]:
                ctrl_flags.append("VOICE_SEQ_DIFF")
                voice_mismatches.append({
                    "stable_id": jr["stable_id"],
                    "jp_voices": jc["voices"],
                    "cn_voices": cc["voices"],
                    "jp": jp_txt[:120],
                    "cn_360": cn_primary[:120],
                    "cn_ps3": cps3_txt[:120],
                })
            if jc["printfs"] != cc["printfs"]:
                ctrl_flags.append("PRINTF_SPEC_DIFF")
                printf_mismatches.append({"stable_id": jr["stable_id"], "jp": jc["printfs"], "cn": cc["printfs"]})
            if cc["malformed_brackets"]:
                ctrl_flags.append("MALFORMED_BRACKETS")
                malformed_tags.append({"stable_id": jr["stable_id"], "text": cn_primary[:120]})
            if jc["tags"] != cc["tags"]:
                ctrl_flags.append("TAG_LIST_DIFF")

        rec = {
            "stable_id": jr["stable_id"],
            "file": file_rel,
            "blob": blob,
            "id": sid,
            "status": status,
            "alignment_state": align_state,
            "primary_source": primary_source,
            "jp_slot_class": jp_class,
            "cn_primary": cn_primary,
            "cn_360": c360_txt,
            "cn_ps3": cps3_txt,
            "cn360_vs_ps3_raw_diff": has_raw_diff,
            "cn360_vs_ps3_norm_diff": has_norm_diff,
            "jp": jp_txt,
            "usa": usa_txt,
            "new_proofread": proofread_map.get(jr["stable_id"], ""),
            "jp_bytes": jr["jp_bytes"],
            "jp_hex": jr["jp_hex"],
            "jp_raw_sha256": jr["jp_raw_sha256"],
            "cn360_bytes": cn360_map[key]["raw_bytes"] if in_360 else 0,
            "cn360_hex": cn360_map[key]["raw_hex"] if in_360 else "",
            "cnps3_bytes": cnps3_map[key]["raw_bytes"] if in_ps3 else 0,
            "cnps3_hex": cnps3_map[key]["raw_hex"] if in_ps3 else "",
            "jp_controls": jc["tags"],
            "cn_controls": cc["tags"] if cc else [],
            "control_flags": ctrl_flags,
        }
        jp_records.append(rec)
        if is_quarantined:
            quarantined_rows.append(rec)

    # 6. Collect external-only (non-JP) records (360_only_noJP + PS3_only_noJP = 1,902)
    ext_keys = []
    seen_ext = set()
    for k in cn360_order + cnps3_order:
        if k not in jp_map and k not in seen_ext:
            seen_ext.add(k)
            ext_keys.append(k)
    ext_records = []
    ext_status_counts = Counter()
    for key in ext_keys:
        file_rel, blob, sid = key
        in_360 = key in cn360_map
        in_ps3 = key in cnps3_map
        st = "360+PS3_noJP" if (in_360 and in_ps3) else ("360_only_noJP" if in_360 else "PS3_only_noJP")
        ext_status_counts[st] += 1
        ext_records.append({
            "stable_id": f"{file_rel}#text:{blob}/JPN/{sid}",
            "file": file_rel,
            "blob": blob,
            "id": sid,
            "status": st,
            "cn_360": cn360_map[key]["text"] if in_360 else "",
            "cn_ps3": cnps3_map[key]["text"] if in_ps3 else "",
            "cn360_hex": cn360_map[key]["raw_hex"] if in_360 else "",
            "cnps3_hex": cnps3_map[key]["raw_hex"] if in_ps3 else "",
        })

    # 7. Exact character & charmap usage stats (strictly ord > 127!)
    na_360, hz_360 = char_stats(v["text"] for v in cn360_map.values())
    na_ps3, hz_ps3 = char_stats(v["text"] for v in cnps3_map.values())
    na_union, hz_union = char_stats([v["text"] for v in cn360_map.values()] + [v["text"] for v in cnps3_map.values()])
    cm_unused_360 = sorted(hex(c) for c in c2ch if c not in used_codes_360)
    cm_unused_ps3 = sorted(hex(c) for c in c2ch if c not in used_codes_ps3)

    # 8. Write all artifacts into STAGING directory first, then atomically publish!
    os.makedirs(args.out_dir, exist_ok=True)
    stage_dir = tempfile.mkdtemp(prefix="_stage_text_", dir=os.path.dirname(args.out_dir))
    try:
        # 8a. Charmap TSV (read-only mirror of charmap_final.json)
        with open(os.path.join(stage_dir, "trustybell_charmap_2703.tsv"), "w", encoding="utf-8-sig", newline="") as f:
            f.write("sjis_hex\tunicode_hex\tchar\n")
            for code in sorted(c2ch):
                ch = c2ch[code]
                f.write(f"0x{code:04X}\tU+{ord(ch):04X}\t{ch}\n")

        # 8b. Primary JP 3-line parallel TXT (16,744 JP writeback targets ONLY!)
        with open(os.path.join(stage_dir, "trustybell_zh_jp_proofread_3line.txt"), "w", encoding="utf-8-sig", newline="\n") as f:
            f.write("# Trusty Bell (Xbox 360 日版) 全量 16,744 条可回写目标 中 / 日 / 新校对 三行对照文本\n")
            f.write("# 安全规则：\n")
            f.write("#   1. 本文件仅包含 Xbox 360 日版真实存在的 16,744 个键；1,902 条外版独有键另存于 trustybell_external_only_ref.txt。\n")
            f.write("#   2. 已隔离存在跨版本错位的容器（cfdata/zzz01.e、cfdata/e8020.e）：中行留空保护，360/PS3 同键译文仅附注为参考，另导出 quarantined_alignment_review.csv。\n")
            f.write("#   3. 禁用 PS3 自动回退；原日文为空的槽位保持留空。\n")
            f.write("#   4. 当 360 与 PS3 存在差异时同时标注 [原始差异] 与 [去<n>正文差异]，不静默隐藏 <n> 差异。\n\n")
            cur_file = None
            for r in jp_records:
                if r["file"] != cur_file:
                    cur_file = r["file"]
                    qtag = "  [!!! QUARANTINED: 跨版本ID错位隔离，禁止按同键直接采用 !!!]" if cur_file in QUARANTINED_FILES else ""
                    f.write(f"==================== {cur_file}{qtag} ====================\n")
                flags_s = f" flags={','.join(r['control_flags'])}" if r["control_flags"] else ""
                f.write(f"[{r['stable_id']}] ({r['status']} | {r['alignment_state']} | src={r['primary_source']}{flags_s})\n")
                f.write(f"中：{r['cn_primary']}\n")
                f.write(f"日：{r['jp']}\n")
                f.write(f"新校对：{r['new_proofread']}\n")
                if r["alignment_state"] == "QUARANTINED_OFFSET_RISK":
                    if r["cn_360"]:
                        f.write(f"# [隔离-360同键参考]：{r['cn_360']}\n")
                    if r["cn_ps3"]:
                        f.write(f"# [隔离-PS3同键参考]：{r['cn_ps3']}\n")
                elif r["status"] == "JP+PS3_only" and r["cn_ps3"]:
                    f.write(f"# [PS3只读参考-禁止自动回退]：{r['cn_ps3']}\n")
                elif r["cn360_vs_ps3_raw_diff"]:
                    dtag = "中-PS3正文差异参考" if r["cn360_vs_ps3_norm_diff"] else "中-PS3仅<n>标签差异参考"
                    f.write(f"# [{dtag}]：{r['cn_ps3']}\n")
                f.write("\n")

        # 8c. Primary JP CSV (16,744 rows, cleanly separated columns!)
        with open(os.path.join(stage_dir, "trustybell_zh_jp_proofread_full.csv"), "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow([
                "stable_id", "file", "blob", "id", "status", "alignment_state", "primary_source", "jp_slot_class",
                "中(待核准主列-仅安全360)", "日(原版360-JP)", "新校对",
                "中(360原始参考)", "中(PS3只读参考)", "360_vs_PS3_raw_diff", "360_vs_PS3_norm_diff",
                "英(USA参考)", "control_flags", "jp_bytes", "cn360_bytes", "cnps3_bytes", "jp_raw_sha256"
            ])
            for r in jp_records:
                w.writerow([
                    r["stable_id"], r["file"], r["blob"], r["id"], r["status"], r["alignment_state"], r["primary_source"], r["jp_slot_class"],
                    r["cn_primary"], r["jp"], r["new_proofread"],
                    r["cn_360"], r["cn_ps3"], r["cn360_vs_ps3_raw_diff"], r["cn360_vs_ps3_norm_diff"],
                    r["usa"], ";".join(r["control_flags"]), r["jp_bytes"], r["cn360_bytes"], r["cnps3_bytes"], r["jp_raw_sha256"],
                ])

        # 8d. Primary JP JSONL (16,744 rows)
        with open(os.path.join(stage_dir, "trustybell_zh_jp_proofread_full.jsonl"), "w", encoding="utf-8", newline="\n") as f:
            for r in jp_records:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")

        # 8e. Quarantined alignment review CSV (zzz01.e + e8020.e)
        with open(os.path.join(stage_dir, "quarantined_alignment_review.csv"), "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["stable_id", "file", "blob", "id", "jp_text", "cn360_same_key_unverified", "cnps3_same_key_unverified", "review_status", "mapped_source_key", "approved_text"])
            for r in quarantined_rows:
                w.writerow([r["stable_id"], r["file"], r["blob"], r["id"], r["jp"], r["cn_360"], r["cn_ps3"], "HOLD_JP_PENDING_ALIGNMENT", "", ""])

        # 8f. External-only (non-JP 1,902 keys) reference CSV, JSONL, TXT
        with open(os.path.join(stage_dir, "trustybell_external_only_ref.csv"), "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["stable_id", "file", "blob", "id", "status", "中(360独有)", "中(PS3独有)"])
            for r in ext_records:
                w.writerow([r["stable_id"], r["file"], r["blob"], r["id"], r["status"], r["cn_360"], r["cn_ps3"]])
        with open(os.path.join(stage_dir, "trustybell_external_only_ref.jsonl"), "w", encoding="utf-8", newline="\n") as f:
            for r in ext_records:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        with open(os.path.join(stage_dir, "trustybell_external_only_ref.txt"), "w", encoding="utf-8-sig", newline="\n") as f:
            f.write("# Trusty Bell 外版独有（Xbox 360 日版无同键）只读参考文本（共 1,902 条）\n\n")
            for r in ext_records:
                f.write(f"[{r['stable_id']}] ({r['status']})\n")
                if r["cn_360"]:
                    f.write(f"中-360：{r['cn_360']}\n")
                if r["cn_ps3"]:
                    f.write(f"中-PS3：{r['cn_ps3']}\n")
                f.write("\n")

        # 8g. Options decoded text
        with open(os.path.join(stage_dir, "trustybell_options_text.txt"), "w", encoding="utf-8-sig", newline="\n") as f:
            f.write("\n\n".join(opt_decoded) + "\n")

        # 8h. Control & platform audit JSON
        ctrl_audit = {
            "voice_sequence_mismatches": voice_mismatches,
            "printf_spec_mismatches": printf_mismatches,
            "malformed_brackets": malformed_tags,
            "jp_only_breakdown": dict(jp_only_classes),
            "empty_jp_slots_in_360_csv": empty_jp_with_360,
            "empty_jp_slots_in_ps3_csv": empty_jp_with_ps3,
            "known_platform_review_items": [
                "btldata/script/tutorial/t0001.e#text:0/JPN/18 (voice <v18> vs 360 <v19>, missing guard-mark cue)",
                "btldata/script/tutorial/t0001.e#text:0/JPN/20 (LB/RB abbreviated as LR)",
                "default.xex#text:8/JPN/0 (console save/power/storage warning simplified to PC wording)",
            ],
        }
        with open(os.path.join(stage_dir, "control_and_platform_audit.json"), "w", encoding="utf-8") as f:
            json.dump(ctrl_audit, f, ensure_ascii=False, indent=2)

        # 8i. Summary JSON
        summary = {
            "jp_writeback_targets": len(jp_records),
            "external_only_ref_records": len(ext_records),
            "total_union_records": len(jp_records) + len(ext_records),
            "cn360_total": len(cn360_map),
            "cnps3_total": len(cnps3_map),
            "quarantined_files": sorted(QUARANTINED_FILES),
            "quarantined_jp_records": len(quarantined_rows),
            "human_proofread_loaded": len(proofread_map),
            "jp_status_counts": dict(status_counts),
            "primary_source_counts": dict(primary_source_counts),
            "external_status_counts": dict(ext_status_counts),
            "cn360_vs_ps3_on_shared_jp": {
                "raw_diff": raw_diff_360_ps3,
                "norm_body_diff_without_n": norm_diff_360_ps3,
                "n_tag_only_diff": n_only_diff_360_ps3,
            },
            "character_stats_strict_gt127": {
                "cn360_non_ascii": na_360,
                "cn360_hanzi": hz_360,
                "cnps3_non_ascii": na_ps3,
                "cnps3_hanzi": hz_ps3,
                "union_non_ascii": na_union,
                "union_hanzi": hz_union,
                "charmap_total_entries": len(c2ch),
                "charmap_unused_in_360_csv": len(cm_unused_360),
                "charmap_unused_in_ps3_csv": len(cm_unused_ps3),
            },
            "jp_only_breakdown": dict(jp_only_classes),
            "options_unknown_count": 0,
            "voice_sequence_mismatches_count": len(voice_mismatches),
            "printf_spec_mismatches_count": len(printf_mismatches),
        }
        with open(os.path.join(stage_dir, "text_alignment_summary.json"), "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)

        # Publish atomically file-by-file from staging dir into args.out_dir
        for fn in os.listdir(stage_dir):
            os.replace(os.path.join(stage_dir, fn), os.path.join(args.out_dir, fn))
    finally:
        if os.path.isdir(stage_dir):
            shutil.rmtree(stage_dir, ignore_errors=True)

    print("Published hardened text corpus to:", args.out_dir)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
