"""Audit all 66 finished Chinese PNGs (read-only) against JP Xbox 360 unpacked containers,
and check BTX-vs-NTX2 ordering/4KB-alignment invariants across ALL 545 .e files!
"""
import hashlib
import json
import os
import sys
from collections import Counter
from PIL import Image

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from inventory_textures import find_textures
from btx_strict import scan_btx_strict

FINISHED_DIR = r"E:\Codex\dot\TrustyBell_game_body_jp_中文成品"
UNPACKED_DIR = r"e:\Gemini\trustybell_analysis\work\jp_unpacked"
OUT_JSON = r"e:\Gemini\trustybell_analysis\output\porting_audit\finished_66_images_writeback_manifest.json"


def block_bytes(fmt: str) -> int:
    return {"DXT1": 8, "DXT3": 16, "DXT5": 16, "RGBA8": 4, "BGRA8": 4, "V8U8": 2}.get(fmt, 0)


def is_bc(fmt: str) -> bool:
    return fmt in ("DXT1", "DXT3", "DXT5")


def log2_ceil(v: int) -> int:
    b = 0
    while (1 << b) < v:
        b += 1
    return b


def mip_level_bytes_tiled(w: int, h: int, fmt: str) -> int:
    blk = 4 if is_bc(fmt) else 1
    wb = (w + blk - 1) // blk
    hb = (h + blk - 1) // blk
    pitch_mt = max(1, ((wb + 31) // 32))
    h_aligned = ((hb + 31) // 32) * 32
    return pitch_mt * 32 * h_aligned * block_bytes(fmt)


def predict_mip_layout(tx: dict) -> dict:
    w, h, fmt = tx["width"], tx["height"], tx["format"]
    bb = block_bytes(fmt)
    if bb == 0:
        return {"mode": "unsupported_format", "exact_match": False, "levels": 0, "predicted_bytes": 0}

    if tx["kind"] == "NTEX" or not tx["tiled"]:
        # Linear: check level-0 only AND tight mip-chain
        blk = 4 if is_bc(fmt) else 1
        lw, lh = w, h
        acc = 0
        levels = 0
        level_sizes = []
        while True:
            sz = ((lw + blk - 1) // blk) * ((lh + blk - 1) // blk) * bb
            if acc + sz > tx["pix_size"]:
                break
            acc += sz
            levels += 1
            level_sizes.append(sz)
            if acc == tx["pix_size"] or (lw == 1 and lh == 1):
                break
            lw = max(1, lw // 2)
            lh = max(1, lh // 2)
        l0_sz = ((w + blk - 1) // blk) * ((h + blk - 1) // blk) * bb
        return {
            "mode": "linear",
            "level0_bytes": l0_sz,
            "levels_fitting": levels,
            "predicted_bytes": acc,
            "exact_match": (acc == tx["pix_size"]),
            "remainder_bytes": tx["pix_size"] - acc,
        }
    else:
        log2_min = log2_ceil(min(w, h))
        packed = log2_min - 4 if log2_min > 4 else 0
        total = 0
        for lv in range(packed + 1):
            total += mip_level_bytes_tiled(max(1, w >> lv), max(1, h >> lv), fmt)
        l0_only = mip_level_bytes_tiled(w, h, fmt)
        return {
            "mode": "tiled_xenos",
            "packed_mip_level": packed,
            "level0_bytes": l0_only,
            "predicted_bytes": total,
            "exact_match": (total == tx["pix_size"]) or (l0_only == tx["pix_size"]),
            "exact_full_chain": (total == tx["pix_size"]),
            "exact_level0_only": (l0_only == tx["pix_size"]),
            "remainder_bytes": tx["pix_size"] - total,
        }


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    assert os.path.isdir(FINISHED_DIR), f"Missing {FINISHED_DIR}"
    png_files = []
    for r, _, files in os.walk(FINISHED_DIR):
        for fn in sorted(files):
            if fn.lower().endswith(".png"):
                full = os.path.join(r, fn)
                rel = os.path.relpath(full, FINISHED_DIR).replace("\\", "/")
                png_files.append((rel, full))
    png_files.sort()

    # Cache container parses
    container_cache = {}
    entries = []
    summary = Counter()
    problems = []

    for rel, full in png_files:
        parts = rel.split("/textures/")
        if len(parts) != 2:
            problems.append({"png": rel, "error": "unexpected path layout"})
            continue
        container_rel = parts[0].lower()
        tex_idx = int(os.path.splitext(parts[1])[0])

        # Verify PNG integrity & metadata
        with Image.open(full) as im:
            im.verify()
        with Image.open(full) as im:
            pw, ph = im.size
            pmode = im.mode
            rgba = im.convert("RGBA")
            alpha_extrema = rgba.getchannel("A").getextrema()
            has_transparency = alpha_extrema[0] < 255

        unpacked_path = os.path.join(UNPACKED_DIR, container_rel.replace("/", os.sep))
        if not os.path.isfile(unpacked_path):
            problems.append({"png": rel, "error": f"missing JP container {container_rel}"})
            continue

        if container_rel not in container_cache:
            cdata = open(unpacked_path, "rb").read()
            texs = find_textures(cdata)
            btxs, _ = scan_btx_strict(cdata)
            container_cache[container_rel] = (len(cdata), texs, btxs)

        csize, texs, btxs = container_cache[container_rel]
        if tex_idx >= len(texs):
            problems.append({"png": rel, "error": f"tex_idx {tex_idx} >= {len(texs)} in {container_rel}"})
            continue

        tx = texs[tex_idx]
        dim_match = (pw == tx["width"] and ph == tx["height"])
        pix_abs = tx["offset"] + tx["pix_offset"]
        aligned_4k = (pix_abs % 4096 == 0) if tx["kind"] == "NTX2" else None
        mip_info = predict_mip_layout(tx)

        # Check if any BTX in this container precedes this texture (or ANY NTX2)
        btx_before_this = [b["offset"] for b in btxs if b["offset"] < tx["offset"]]
        ntx2_offsets = [t["offset"] for t in texs if t["kind"] == "NTX2"]
        min_ntx2 = min(ntx2_offsets) if ntx2_offsets else None
        btx_before_any_ntx2 = [b["offset"] for b in btxs if min_ntx2 is not None and b["offset"] < min_ntx2]

        entry = {
            "png_rel": rel,
            "png_sha256": sha256_file(full),
            "png_bytes": os.path.getsize(full),
            "png_size": [pw, ph],
            "png_mode": pmode,
            "png_has_transparency": has_transparency,
            "container": container_rel,
            "container_decoded_bytes": csize,
            "tex_index": tex_idx,
            "jp_kind": tx["kind"],
            "jp_format": tx["format"],
            "jp_size": [tx["width"], tx["height"]],
            "jp_tiled": tx["tiled"],
            "jp_endianness": tx["endianness"],
            "jp_chunk_offset_hex": hex(tx["offset"]),
            "jp_chunk_size": tx["chunk_size"],
            "jp_pix_offset": tx["pix_offset"],
            "jp_pix_abs_hex": hex(pix_abs),
            "jp_pix_size": tx["pix_size"],
            "jp_name": tx["name"],
            "dim_match": dim_match,
            "ntx2_4k_aligned": aligned_4k,
            "mip_layout": mip_info,
            "container_btx_count": len(btxs),
            "btx_before_this_tex": len(btx_before_this),
            "btx_before_any_ntx2": len(btx_before_any_ntx2),
        }
        entries.append(entry)

        summary[f"kind:{tx['kind']}"] += 1
        summary[f"fmt:{tx['format']}"] += 1
        summary[f"tiled:{tx['tiled']}"] += 1
        summary[f"endian:{tx['endianness']}"] += 1
        summary[f"dim_match:{dim_match}"] += 1
        summary[f"mip_exact:{mip_info['exact_match']}"] += 1
        if not dim_match or not mip_info["exact_match"] or (tx["kind"] == "NTX2" and not aligned_4k):
            problems.append({"png": rel, "dim_match": dim_match, "aligned_4k": aligned_4k, "mip": mip_info, "tx": tx})

    # Global structural check across ALL .e files in JP unpacked:
    # Does ANY BTX blob precede ANY NTX2 chunk in ANY .e file?
    all_e_btx_vs_ntx2 = {
        "total_e_files": 0,
        "e_with_both_btx_and_ntx2": 0,
        "e_where_btx_precedes_ntx2": 0,
        "e_where_ntx2_precedes_btx": 0,
        "e_where_interleaved": 0,
        "btx_before_ntx2_examples": [],
    }
    for r, _, files in os.walk(UNPACKED_DIR):
        for fn in sorted(files):
            if not fn.lower().endswith(".e"):
                continue
            all_e_btx_vs_ntx2["total_e_files"] += 1
            full = os.path.join(r, fn)
            rel = os.path.relpath(full, UNPACKED_DIR).replace("\\", "/").lower()
            d = open(full, "rb").read()
            btxs, _ = scan_btx_strict(d)
            if not btxs:
                continue
            texs = find_textures(d)
            ntx2s = [t for t in texs if t["kind"] == "NTX2"]
            if not ntx2s:
                continue
            all_e_btx_vs_ntx2["e_with_both_btx_and_ntx2"] += 1
            min_b, max_b = min(b["offset"] for b in btxs), max(b["offset"] for b in btxs)
            min_t, max_t = min(t["offset"] for t in ntx2s), max(t["offset"] for t in ntx2s)
            if max_b < min_t:
                all_e_btx_vs_ntx2["e_where_btx_precedes_ntx2"] += 1
                if len(all_e_btx_vs_ntx2["btx_before_ntx2_examples"]) < 15:
                    all_e_btx_vs_ntx2["btx_before_ntx2_examples"].append({
                        "file": rel,
                        "first_btx": hex(min_b),
                        "last_btx": hex(max_b),
                        "first_ntx2": hex(min_t),
                        "first_ntx2_pix_abs": hex(ntx2s[0]["offset"] + ntx2s[0]["pix_offset"]),
                        "btx_count": len(btxs),
                        "ntx2_count": len(ntx2s),
                    })
            elif max_t < min_b:
                all_e_btx_vs_ntx2["e_where_ntx2_precedes_btx"] += 1
            else:
                all_e_btx_vs_ntx2["e_where_interleaved"] += 1
                if len(all_e_btx_vs_ntx2["btx_before_ntx2_examples"]) < 15:
                    all_e_btx_vs_ntx2["btx_before_ntx2_examples"].append({
                        "file": rel,
                        "interleaved": True,
                        "first_btx": hex(min_b),
                        "first_ntx2": hex(min_t),
                    })

    if problems or len(entries) != 66:
        raise ValueError(f"Invalid image set: {problems}")
    for row in entries:
        original = os.path.join(os.path.dirname(OUT_JSON), "../images/game_body_jp", row["png_rel"])
        row["original_sha256"] = sha256_file(original)
        row["changed"] = row["original_sha256"] != row["png_sha256"]
    out = {
        "source_dir_readonly": FINISHED_DIR,
        "total_pngs": len(png_files),
        "audited_entries": len(entries),
        "unique_containers": len(container_cache),
        "summary": dict(summary),
        "problems": problems,
        "all_e_btx_vs_ntx2_ordering": all_e_btx_vs_ntx2,
        "entries": entries,
    }
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    print(f"Audited {len(entries)}/{len(png_files)} PNGs across {len(container_cache)} containers.")
    print(f"Summary: {dict(summary)}")
    print(f"Problems: {len(problems)}")
    for p in problems[:10]:
        print("  PROBLEM:", p)
    print(f"All .e BTX vs NTX2 ordering: { {k: v for k, v in all_e_btx_vs_ntx2.items() if k != 'btx_before_ntx2_examples'} }")
    if all_e_btx_vs_ntx2["btx_before_ntx2_examples"]:
        print("  Examples where BTX precedes NTX2:", all_e_btx_vs_ntx2["btx_before_ntx2_examples"][:5])
    print(f"Saved {OUT_JSON}")


if __name__ == "__main__":
    main()
