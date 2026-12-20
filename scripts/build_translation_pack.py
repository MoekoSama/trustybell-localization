"""Build standalone translation pack at e:/Gemini/trustybell_translation_pack/
from the verified outputs in e:/Gemini/trustybell_analysis/output/text/.

Creates:
  - text/                  (isolated copies of all verified text & audit files)
  - chunks/                (lossless split of trustybell_zh_jp_proofread_3line.txt by container boundary, ~350 records/chunk)
  - chunks_manifest.json   (exact chunk boundaries, record counts, SHA-256)
"""
import hashlib
import json
import os
import shutil

SRC_TEXT = r"e:\Gemini\trustybell_analysis\output\text"
PACK_ROOT = r"e:\Gemini\trustybell_translation_pack"
DST_TEXT = os.path.join(PACK_ROOT, "text")
DST_CHUNKS = os.path.join(PACK_ROOT, "chunks")


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def parse_3line_sections(full_text: str):
    """Split 3-line txt losslessly into (preamble, list of (file_name, section_text, record_count))."""
    lines = full_text.splitlines(keepends=True)
    preamble = []
    sections = []
    cur_name = None
    cur_lines = []
    cur_count = 0

    for ln in lines:
        if ln.startswith("==================== ") and " ====================" in ln:
            if cur_name is not None:
                sections.append((cur_name, "".join(cur_lines), cur_count))
            # Extract container filename (before optional quarantine tag)
            body = ln[len("==================== "):].split(" ====================")[0]
            cur_name = body.split("  [!!!")[0].strip()
            cur_lines = [ln]
            cur_count = 0
        elif cur_name is None:
            preamble.append(ln)
        else:
            cur_lines.append(ln)
            if ln.startswith("[") and "#text:" in ln:
                cur_count += 1
    if cur_name is not None:
        sections.append((cur_name, "".join(cur_lines), cur_count))
    return "".join(preamble), sections


def split_large_section(file_name: str, sec_text: str, max_records: int = 350):
    """Split a very large single-file section (e.g., default.xex, zzz01.e) cleanly at record boundaries."""
    lines = sec_text.splitlines(keepends=True)
    header_line = lines[0]
    records = []
    cur_rec = []
    for ln in lines[1:]:
        if ln.startswith("[") and "#text:" in ln:
            if cur_rec:
                records.append("".join(cur_rec))
            cur_rec = [ln]
        else:
            cur_rec.append(ln)
    if cur_rec:
        records.append("".join(cur_rec))

    parts = []
    for i in range(0, len(records), max_records):
        sub = records[i:i + max_records]
        part_text = (header_line if i == 0 else "") + "".join(sub)
        parts.append((file_name, part_text, len(sub), i == 0))
    return parts


def main():
    os.makedirs(DST_TEXT, exist_ok=True)
    if os.path.isdir(DST_CHUNKS):
        shutil.rmtree(DST_CHUNKS)
    os.makedirs(DST_CHUNKS, exist_ok=True)

    # 1. Copy canonical text & audit files into pack/text/
    copy_files = [
        "trustybell_zh_jp_proofread_3line.txt",
        "trustybell_zh_jp_proofread_full.csv",
        "trustybell_zh_jp_proofread_full.jsonl",
        "quarantined_alignment_review.csv",
        "control_and_platform_audit.json",
        "trustybell_external_only_ref.txt",
        "trustybell_external_only_ref.csv",
        "trustybell_options_text.txt",
        "text_alignment_summary.json",
    ]
    copied = []
    for fn in copy_files:
        src = os.path.join(SRC_TEXT, fn)
        dst = os.path.join(DST_TEXT, fn)
        shutil.copy2(src, dst)
        copied.append((fn, os.path.getsize(dst)))

    # 2. Losslessly split trustybell_zh_jp_proofread_3line.txt into chunks (~350 records each)
    src_3line = os.path.join(DST_TEXT, "trustybell_zh_jp_proofread_3line.txt")
    full_text = open(src_3line, "r", encoding="utf-8-sig").read()
    preamble, sections = parse_3line_sections(full_text)

    # Verify lossless section parse first!
    assert preamble + "".join(s[1] for s in sections) == full_text, "Section parse is not lossless!"

    chunks = []
    cur_buf = [preamble]
    cur_files = []
    cur_recs = 0
    chunk_idx = 0

    def flush_chunk(tag_override=None):
        nonlocal chunk_idx, cur_buf, cur_files, cur_recs
        if cur_recs == 0:
            return
        chunk_idx += 1
        tag = tag_override or ("misc" if len(cur_files) > 1 else cur_files[0].replace("/", "_").replace(".", "_"))
        fname = f"chunk_{chunk_idx:03d}_{tag}.txt"
        body = "".join(cur_buf)
        out_p = os.path.join(DST_CHUNKS, fname)
        with open(out_p, "w", encoding="utf-8-sig", newline="\n") as f:
            f.write(body)
        chunks.append({
            "chunk_file": f"chunks/{fname}",
            "record_count": cur_recs,
            "files": sorted(set(cur_files)),
            "is_quarantined_chunk": any(fn in ("cfdata/zzz01.e", "cfdata/e8020.e") for fn in cur_files),
            "is_xex_chunk": ("default.xex" in cur_files),
            "baseline_sha256": sha256_bytes(body.encode("utf-8")),
        })
        cur_buf = []
        cur_files = []
        cur_recs = 0

    for fname, sec_text, rcnt in sections:
        is_special = fname in ("cfdata/zzz01.e", "cfdata/e8020.e", "default.xex")
        if is_special:
            flush_chunk()
            parts = split_large_section(fname, sec_text, max_records=350)
            for p_idx, (_, ptext, pcnt, _) in enumerate(parts, 1):
                cur_buf = [ptext]
                cur_files = [fname]
                cur_recs = pcnt
                base_tag = fname.replace("/", "_").replace(".", "_")
                tag = f"{base_tag}_p{p_idx:02d}" if len(parts) > 1 else base_tag
                if fname in ("cfdata/zzz01.e", "cfdata/e8020.e"):
                    tag = "QUARANTINED_" + tag
                flush_chunk(tag_override=tag)
            continue

        if cur_recs > 0 and cur_recs + rcnt > 380:
            flush_chunk()
        cur_buf.append(sec_text)
        cur_files.append(fname)
        cur_recs += rcnt
    flush_chunk()

    # 3. Verify 100% lossless reassembly of all chunks == original 3-line txt!
    reassembled = "".join(
        open(os.path.join(PACK_ROOT, c["chunk_file"]), "r", encoding="utf-8-sig").read()
        for c in chunks
    )
    assert reassembled == full_text, "Reassembled chunks do NOT match original 3-line txt byte-for-byte!"
    total_recs = sum(c["record_count"] for c in chunks)
    assert total_recs == 16744, f"Expected 16744 total chunk records, got {total_recs}"

    manifest = {
        "source_file": "text/trustybell_zh_jp_proofread_3line.txt",
        "source_sha256": sha256_bytes(full_text.encode("utf-8")),
        "total_records": total_recs,
        "total_chunks": len(chunks),
        "chunks": chunks,
    }
    with open(os.path.join(PACK_ROOT, "chunks_manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    print(f"Copied {len(copied)} text/audit files to {DST_TEXT}")
    print(f"Created {len(chunks)} lossless chunks ({total_recs} records, exact reassembly verified) in {DST_CHUNKS}")


if __name__ == "__main__":
    main()
