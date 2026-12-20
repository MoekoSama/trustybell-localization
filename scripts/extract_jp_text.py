import json
import os
import sys
import time

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\refs")
from scripts_btx import find_btx

UNPACKED = r"e:\Gemini\trustybell_analysis\work\jp_unpacked"
XEX_UNPACKED = r"e:\Gemini\trustybell_analysis\work\default_jp_unpacked.xex"
OUT_JSON = r"e:\Gemini\trustybell_analysis\work\jp_text_all.json"


def decode_sjis(b: bytes) -> str:
    try:
        return b.decode("cp932")
    except UnicodeDecodeError:
        return b.decode("cp932", errors="replace")


def main():
    t0 = time.time()
    records = []
    stats = {"e_files_scanned": 0, "e_files_with_btx": 0, "e_blobs": 0, "e_strings": 0,
             "bmd_bop_with_btx": 0, "xex_blobs": 0, "xex_strings": 0, "langs_seen": set()}

    # 1. Scan all unpacked .e, .bmd, .bop files
    all_files = []
    for r, dirs, files in os.walk(UNPACKED):
        for fn in sorted(files):
            ext = os.path.splitext(fn)[1].lower()
            if ext in (".e", ".bmd", ".bop"):
                full = os.path.join(r, fn)
                rel = os.path.relpath(full, UNPACKED).replace("\\", "/").lower()
                all_files.append((rel, full, ext))
    all_files.sort()

    for rel, full, ext in all_files:
        if ext == ".e":
            stats["e_files_scanned"] += 1
        data = open(full, "rb").read()
        blobs = find_btx(data)
        if not blobs:
            continue
        if ext == ".e":
            stats["e_files_with_btx"] += 1
            stats["e_blobs"] += len(blobs)
        else:
            stats["bmd_bop_with_btx"] += 1
            print(f"  NOTE: non-.e BTX in {rel}: {len(blobs)} blobs")
        for blob_idx, (off, langs) in enumerate(blobs):
            for lk in langs:
                stats["langs_seen"].add(lk)
            jp_entries = langs.get("JPN ", {})
            en_entries = langs.get("USA ", {})
            for sid in sorted(jp_entries):
                raw_jp = jp_entries[sid]
                rec = {
                    "file": rel,
                    "blob": blob_idx,
                    "id": sid,
                    "btx_offset": off,
                    "jp_text": decode_sjis(raw_jp),
                    "jp_hex": raw_jp.hex(),
                    "jp_bytes": len(raw_jp),
                    "langs": sorted(k.strip() for k in langs.keys()),
                }
                if sid in en_entries:
                    rec["usa_text"] = en_entries[sid].decode("cp1252", errors="replace")
                records.append(rec)
                if ext == ".e":
                    stats["e_strings"] += 1

    # 2. Scan default_jp_unpacked.xex
    xex_data = open(XEX_UNPACKED, "rb").read()
    xex_blobs = find_btx(xex_data)
    stats["xex_blobs"] = len(xex_blobs)
    for blob_idx, (off, langs) in enumerate(xex_blobs):
        for lk in langs:
            stats["langs_seen"].add(lk)
        jp_entries = langs.get("JPN ", {})
        en_entries = langs.get("USA ", {})
        for sid in sorted(jp_entries):
            raw_jp = jp_entries[sid]
            rec = {
                "file": "default.xex",
                "blob": blob_idx,
                "id": sid,
                "btx_offset": off,
                "jp_text": decode_sjis(raw_jp),
                "jp_hex": raw_jp.hex(),
                "jp_bytes": len(raw_jp),
                "langs": sorted(k.strip() for k in langs.keys()),
            }
            if sid in en_entries:
                rec["usa_text"] = en_entries[sid].decode("cp1252", errors="replace")
            records.append(rec)
            stats["xex_strings"] += 1

    stats["langs_seen"] = sorted(stats["langs_seen"])
    stats["total_jp_records"] = len(records)
    print(f"Extracted JP BTX in {time.time()-t0:.2f}s:")
    for k, v in stats.items():
        print(f"  {k}: {v}")

    # Show first 5 .e records and first 5 default.xex records
    print("\nSample .e JP records:")
    for r in records[:5]:
        print(f"  {r['file']}#{r['blob']}/{r['id']}: {r['jp_text'][:80]}")
    xex_recs = [r for r in records if r["file"] == "default.xex"]
    print(f"\nSample default.xex JP records (total {len(xex_recs)} across {stats['xex_blobs']} blobs):")
    for r in xex_recs[:10]:
        print(f"  {r['file']}#{r['blob']}/{r['id']}: {r['jp_text'][:80]}")

    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump({"stats": stats, "records": records}, f, ensure_ascii=False)
    print(f"\nSaved {OUT_JSON} ({os.path.getsize(OUT_JSON):,} B)")


if __name__ == "__main__":
    main()
