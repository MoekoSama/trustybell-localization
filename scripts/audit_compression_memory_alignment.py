"""Step 5: Comprehensive empirical audit of:
1. index.vmtoc (1,107 JP records): exact flag histogram, on-disc vs decoded sizes, top RAM footprints,
   and exact disc footprint delta for all modified files under flag=0 (Stored) vs flag=1 (LZSS).
2. Real LZSS (flag=1) compression & byte-exact round-trip decode benchmarks on rebuilt p1.fnt, p1_g.fnt,
   and representative modified .e / .bmd files.
3. Exact 7 interleaved BTX+NTX2 .e files audit (proving why 0-delta Mode B avoids 4KB NTX2 misalignment).
4. Disassembly snippet of sub_82192488 (font loader in default_jp_unpacked.xex).
"""
import json
import os
import hashlib
import struct
import sys
import time
from collections import Counter

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\refs")
sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
import scripts_unpack_e as unpack_e
sys.modules["unpack_e"] = unpack_e
import scripts_repack_e as repack_e
from inventory_textures import find_textures
from btx_strict import scan_btx_strict

JP_ASSETS = r"d:\Trusty Bell - Chopin no Yume (Japan)"
JP_TOC = os.path.join(JP_ASSETS, "index.vmtoc")
UNPACKED_DIR = r"e:\Gemini\trustybell_analysis\work\jp_unpacked"
XEX_UNPACKED = r"e:\Gemini\trustybell_analysis\work\default_jp_unpacked.xex"

REBUILT_P1 = r"e:\Gemini\trustybell_analysis\output\font_rebuild\p1.fnt"
REBUILT_G = r"e:\Gemini\trustybell_analysis\output\font_rebuild\p1_g.fnt"
TEXT_AUDIT_JSON = r"e:\Gemini\trustybell_analysis\output\porting_audit\new_text_btx_capacity_manifest.json"
IMG_AUDIT_JSON = r"e:\Gemini\trustybell_analysis\output\porting_audit\finished_66_images_writeback_manifest.json"
XEX_AUDIT_JSON = r"e:\Gemini\trustybell_analysis\output\porting_audit\xex_btx_and_sections_analysis.json"
OUT_JSON = r"e:\Gemini\trustybell_analysis\output\porting_audit\compression_and_memory_audit.json"


def parse_vmtoc(path: str):
    d = open(path, "rb").read()
    assert len(d) % 48 == 0
    recs = []
    for i in range(len(d) // 48):
        chunk = d[i * 48:(i + 1) * 48]
        name = chunk[:32].split(b"\x00", 1)[0].decode("ascii")
        dec_size, flag = struct.unpack_from(">IB", chunk, 32)
        ts = struct.unpack_from(">I", chunk, 44)[0]
        recs.append({"idx": i, "name": name, "norm": name.lower().replace("\\", "/"), "decoded_size": dec_size, "flag": flag, "ts": ts})
    return recs


def main():
    recs = parse_vmtoc(JP_TOC)
    flag_hist = Counter(r["flag"] for r in recs)
    is_sorted = all(recs[i]["name"].lower() <= recs[i + 1]["name"].lower() for i in range(len(recs) - 1))

    # Map on-disc sizes for all TOC entries
    total_disc = 0
    total_decoded = 0
    rec_map = {}
    for r in recs:
        p = os.path.join(JP_ASSETS, r["name"])
        disc_sz = os.path.getsize(p) if os.path.isfile(p) else 0
        r["disc_size"] = disc_sz
        total_disc += disc_sz
        total_decoded += r["decoded_size"]
        rec_map[r["norm"]] = r

    # Identify the exact set of modified asset files under assets/
    text_audit = json.load(open(TEXT_AUDIT_JSON, encoding="utf-8"))
    img_audit = json.load(open(IMG_AUDIT_JSON, encoding="utf-8"))
    text_files = sorted({b["file"] for b in text_audit["per_blob"] if b["changed"] and b["file"] != "default.xex"})
    img_files = sorted({e["container"] for e in img_audit["entries"] if e["changed"]})
    font_files = ["p1.fnt", "p1_g.fnt"]
    all_mod_files = sorted(set(text_files) | set(img_files) | set(font_files))
    overlap_text_img = sorted(set(text_files) & set(img_files))

    if set(all_mod_files) - rec_map.keys() or any(not rec_map[f]["disc_size"] for f in all_mod_files):
        raise ValueError("Missing assets or TOC entry")
    mod_orig_disc = sum(rec_map[f]["disc_size"] for f in all_mod_files if f in rec_map)
    mod_orig_decoded = sum(rec_map[f]["decoded_size"] for f in all_mod_files if f in rec_map)
    # Adjust for rebuilt p1.fnt & p1_g.fnt decoded size savings
    new_p1_sz = os.path.getsize(REBUILT_P1)
    new_g_sz = os.path.getsize(REBUILT_G)
    font_dec_delta = (new_p1_sz + new_g_sz) - (rec_map["p1.fnt"]["decoded_size"] + rec_map["p1_g.fnt"]["decoded_size"])
    mod_new_decoded = mod_orig_decoded + font_dec_delta

    # Breakdown by category
    cat_stats = {}
    for cname, flist in [("text_e_only", sorted(set(text_files) - set(img_files))),
                         ("img_e_and_text_overlap", overlap_text_img),
                         ("img_e_only", sorted((set(img_files) - set(text_files)) - {"appkeep.bmd", "title.bmd"})),
                         ("bmd_textures", ["appkeep.bmd", "title.bmd"]),
                         ("fonts", ["p1.fnt", "p1_g.fnt"])]:
        od = sum(rec_map[f]["disc_size"] for f in flist if f in rec_map)
        odec = sum(rec_map[f]["decoded_size"] for f in flist if f in rec_map)
        cat_stats[cname] = {"count": len(flist), "orig_disc_bytes": od, "orig_decoded_bytes": odec, "stored_delta_bytes": odec - od}

    # Real LZSS (flag=1) benchmarks + byte-exact round-trip verification!
    repack_e.MAX_CANDIDATES = 16
    bench_targets = [
        ("p1.fnt (rebuilt)", REBUILT_P1, rec_map["p1.fnt"]["disc_size"]),
        ("p1_g.fnt (rebuilt)", REBUILT_G, rec_map["p1_g.fnt"]["disc_size"]),
        ("cfdata/e9038.e (cutscene + PNG)", os.path.join(UNPACKED_DIR, "cfdata", "e9038.e"), rec_map["cfdata/e9038.e"]["disc_size"]),
        ("cfdata/fmt09.e (field + BTX)", os.path.join(UNPACKED_DIR, "cfdata", "fmt09.e"), rec_map["cfdata/fmt09.e"]["disc_size"]),
    ]
    benchmarks = []
    for label, fpath, orig_f3_bytes in bench_targets:
        raw = open(fpath, "rb").read()
        t0 = time.time()
        lz_blob, flag = repack_e.encode_lzss(raw)
        enc_s = time.time() - t0
        # Byte-exact round-trip decode via unpack_e.unpack!
        t1 = time.time()
        back = unpack_e.unpack(lz_blob, len(raw), flag)
        dec_s = time.time() - t1
        assert back == raw, f"LZSS round-trip FAILED on {label}!"
        benchmarks.append({
            "label": label,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "decoded_bytes_flag0": len(raw),
            "lzss_bytes_flag1": len(lz_blob),
            "orig_jp_flag3_bytes": orig_f3_bytes,
            "lzss_ratio_pct": round(100.0 * len(lz_blob) / len(raw), 2),
            "flag3_ratio_pct": round(100.0 * orig_f3_bytes / len(raw), 2),
            "delta_flag0_vs_flag3": len(raw) - orig_f3_bytes,
            "delta_flag1_vs_flag3": len(lz_blob) - orig_f3_bytes,
            "encode_sec": round(enc_s, 2),
            "decode_sec": round(dec_s, 2),
            "roundtrip_byte_exact": True,
        })
        print(f"  [LZSS PASS] {label:36s}: dec={len(raw):9d} | lzss={len(lz_blob):9d} ({100*len(lz_blob)/len(raw):5.1f}%) | orig_f3={orig_f3_bytes:9d} ({100*orig_f3_bytes/len(raw):5.1f}%) | {enc_s:.2f}s", flush=True)

    # Top 15 largest decoded files in JP index.vmtoc (for RAM peak analysis)
    top15 = sorted(recs, key=lambda r: r["decoded_size"], reverse=True)[:15]
    top15_out = [{"name": r["norm"], "decoded_bytes": r["decoded_size"], "decoded_mib": round(r["decoded_size"] / (1024 * 1024), 2), "disc_bytes": r["disc_size"], "flag": r["flag"]} for r in top15]

    # Exact list of ALL 7 interleaved BTX+NTX2 .e files
    interleaved_details = []
    modeA_ov_files = {x["file"] for x in text_audit["modeA_strict_jpn_inplace"]["e_overflows"]}
    for r, _, files in os.walk(UNPACKED_DIR):
        for fn in sorted(files):
            if not fn.lower().endswith(".e"):
                continue
            full = os.path.join(r, fn)
            rel = os.path.relpath(full, UNPACKED_DIR).replace("\\", "/").lower()
            d = open(full, "rb").read()
            btxs, _ = scan_btx_strict(d)
            if not btxs:
                continue
            ntx2s = [t for t in find_textures(d) if t["kind"] == "NTX2"]
            if not ntx2s:
                continue
            min_b, max_b = min(b["offset"] for b in btxs), max(b["offset"] for b in btxs)
            min_t, max_t = min(t["offset"] for t in ntx2s), max(t["offset"] for t in ntx2s)
            if not (max_t < min_b):
                # Count how many NTX2 follow the first BTX
                after_btx = [t for t in ntx2s if t["offset"] > min_b]
                all_4k = all(((t["offset"] + t["pix_offset"]) % 4096 == 0) for t in after_btx)
                interleaved_details.append({
                    "file": rel,
                    "btx_count": len(btxs),
                    "first_btx_hex": hex(min_b),
                    "ntx2_total": len(ntx2s),
                    "ntx2_after_first_btx": len(after_btx),
                    "first_ntx2_after_btx_hex": hex(after_btx[0]["offset"]) if after_btx else None,
                    "all_post_btx_ntx2_4k_aligned": all_4k,
                    "has_modeA_text_overflow": rel in modeA_ov_files,
                })

    # Inspect sub_82192488 (font loader in default_jp_unpacked.xex) for calls & immediates
    xa = json.load(open(XEX_AUDIT_JSON, encoding="utf-8"))
    xex_data = open(XEX_UNPACKED, "rb").read()
    text_sec = [s for s in xa["pe_sections"] if s["name"] == ".text"][0]
    va0, fo0 = text_sec["va"], text_sec["file_off"]
    font_loader_calls = []
    fn_va = 0x82192488
    for i in range(60):
        va = fn_va + i * 4
        w = struct.unpack_from(">I", xex_data, fo0 + (va - va0))[0]
        op = w >> 26
        if op == 18:
            li = w & 0x03FFFFFC
            if li & 0x02000000:
                li -= 0x04000000
            lk = "bl" if (w & 1) else "b"
            font_loader_calls.append({"va": hex(va), "insn": f"{lk} 0x{(va + li) & 0xFFFFFFFF:08x}"})
        if w == 0x4E800020:  # blr
            font_loader_calls.append({"va": hex(va), "insn": "blr"})
            break

    # Compute full game disc size (all files in d:\Trusty Bell - Chopin no Yume (Japan))
    game_root = r"d:\Trusty Bell - Chopin no Yume (Japan)"
    full_game_disc = 0
    for r, _, files in os.walk(game_root):
        for fn in files:
            full_game_disc += os.path.getsize(os.path.join(r, fn))

    appkeep_dec = rec_map["appkeep.bmd"]["decoded_size"]
    appkeep_heap = 0x3A00000  # 60,817,408 B

    out = {
        "index_vmtoc": {
            "record_count": len(recs),
            "file_bytes": os.path.getsize(JP_TOC),
            "sorted_lowercase_ok": is_sorted,
            "flag_histogram": {str(k): v for k, v in sorted(flag_hist.items())},
            "all_assets_orig_disc_bytes": total_disc,
            "all_assets_orig_decoded_bytes": total_decoded,
            "full_game_tree_disc_bytes": full_game_disc,
            "xgd2_dvd9_cap_bytes": 7835492352,
        },
        "assets_to_pack": all_mod_files,
        "modified_assets_scope": {
            "text_e_count": len(text_files),
            "img_container_count": len(img_files),
            "overlap_text_and_img_e_count": len(overlap_text_img),
            "font_count": 2,
            "total_unique_modified_assets": len(all_mod_files),
            "mod_orig_disc_bytes": mod_orig_disc,
            "mod_orig_decoded_bytes": mod_orig_decoded,
            "mod_new_decoded_bytes_flag0": mod_new_decoded,
            "flag0_disc_delta_bytes": mod_new_decoded - mod_orig_disc,
            "projected_full_game_all_flag0_bytes": full_game_disc + (mod_new_decoded - mod_orig_disc),
            "fits_xgd2_dvd9_if_all_flag0": (full_game_disc + (mod_new_decoded - mod_orig_disc)) < 7835492352,
            "by_category": cat_stats,
        },
        "lzss_roundtrip_benchmarks": benchmarks,
        "memory_budgets": {
            "xbox360_unified_ram_bytes": 512 * 1024 * 1024,
            "appkeep_heap_bytes": appkeep_heap,
            "appkeep_bmd_decoded_bytes": appkeep_dec,
            "appkeep_headroom_bytes": appkeep_heap - appkeep_dec,
            "appkeep_edit_delta_bytes": 0,
            "fonts_jp_decoded_bytes": rec_map["p1.fnt"]["decoded_size"] + rec_map["p1_g.fnt"]["decoded_size"],
            "fonts_rebuilt_decoded_bytes": new_p1_sz + new_g_sz,
            "fonts_decoded_delta_bytes": font_dec_delta,
            "fonts_139mod_decoded_bytes": 2847528 + 2850520,
            "top15_largest_decoded_assets": top15_out,
        },
        "interleaved_btx_ntx2_e_files": interleaved_details,
        "font_loader_sub_82192488_calls": font_loader_calls,
    }
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    print("\n================ COMPRESSION / MEMORY / ALIGNMENT SUMMARY ================")
    print(f"index.vmtoc: {len(recs)} records ({os.path.getsize(JP_TOC)} B), sorted={is_sorted}, flags={dict(flag_hist)}")
    print(f"Full game tree on disc: {full_game_disc/1e9:.3f} GB | Modified {len(all_mod_files)} assets orig disc={mod_orig_disc/1e6:.1f} MB -> flag0={mod_new_decoded/1e6:.1f} MB (delta=+{(mod_new_decoded-mod_orig_disc)/1e6:.1f} MB)")
    print(f"Projected full game if ALL modified assets flag=0: {(full_game_disc + mod_new_decoded - mod_orig_disc)/1e9:.3f} GB (XGD2 DVD9 cap = 7.835 GB, fits={out['modified_assets_scope']['fits_xgd2_dvd9_if_all_flag0']})")
    print(f"APPKEEP heap: {appkeep_heap:,} B | AppKeep.bmd: {appkeep_dec:,} B | headroom: {appkeep_heap-appkeep_dec:,} B (delta=0 B)")
    print(f"Fonts RAM: JP={out['memory_budgets']['fonts_jp_decoded_bytes']:,} B -> Rebuilt={out['memory_budgets']['fonts_rebuilt_decoded_bytes']:,} B (delta={font_dec_delta:+,} B)")
    print(f"Interleaved BTX+NTX2 .e files ({len(interleaved_details)}):")
    for it in interleaved_details:
        print(f"  {it}")
    print(f"sub_82192488 calls: {font_loader_calls}")
    print(f"Saved {OUT_JSON}")


if __name__ == "__main__":
    main()
