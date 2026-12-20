"""PS3 Build Stage 05: Master PS3 Asset Builder & Sparse Delta Generator!
Produces:
- work/ps3_build/patched_eboot/EBOOT_patched.elf & EBOOT.BIN (verified scetool round-trip!)
- work/ps3_build/ps3_delta.zip (compact sparse binary deltas for EBOOT.elf + btldata/campdata/cfdata/root.files + manifest.json)
- work/ps3_build/build_report.json (full accounting of 16,892 BTX writes, 3 7-lang reclaims, 79 textures, 2 fonts, EBOOT patches)
Strictly READ-ONLY on source PS3 archives, E:\Codex\*, and output/PS3_translation/*!
"""
import hashlib
import io
import json
import os
import struct
import sys
import zipfile
from collections import defaultdict
import numpy as np
from PIL import Image, ImageChops, ImageStat

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from btx_strict import scan_btx_strict
from ps3_stage4_texture_pipeline import PS3_ARCHIVES, PS3_INV_JSON, find_ps3_textures, decode_ntx3_level0, read_ps3_entry
from ps3_stage4b_full_image_and_roundtrip import encode_ntx3_dxt
from ps3_build_03_eboot_and_btx_engine import patch_btx_zero_delta, patch_ps3_eboot, resign_eboot_elf, sha256_bytes

PS3_TRANS_DIR = r"e:\Gemini\trustybell_analysis\output\PS3_translation"
ELF_ORIG = r"e:\Gemini\trustybell_analysis\work\ps3_audit\EBOOT.elf"
AUDIT_01 = r"e:\Gemini\trustybell_analysis\work\ps3_build\audit_01_full.json"
PS3_CHARMAP = r"e:\Gemini\trustybell_analysis\work\ps3_build\fonts\ps3_charmap.json"
NEW_P1 = r"e:\Gemini\trustybell_analysis\work\ps3_build\fonts\p1.fnt"
NEW_P1G = r"e:\Gemini\trustybell_analysis\work\ps3_build\fonts\p1_g.fnt"

OUT_BUILD = r"e:\Gemini\trustybell_analysis\work\ps3_build"
OUT_EBOOT_DIR = os.path.join(OUT_BUILD, "patched_eboot")
OUT_DELTA_ZIP = os.path.join(OUT_BUILD, "ps3_delta.zip")
OUT_REPORT = os.path.join(OUT_BUILD, "build_report.json")


def parse_sid(sid: str):
    fn, rest = sid.split("#text:")
    b, _, rid = rest.split("/")
    return fn.lower(), int(b), int(rid)


def encode_ntx3_preserve_lower_menu(im: Image.Image, tx: dict, orig_pix: bytes) -> bytes:
    """Encode title.bmd[13] (1024x512 0x88 tight DXT5) while keeping lower English menu & (C)2007 2008 NBGI byte-identical!"""
    assert tx["base_fmt"] == "DXT5" and not tx["is_linear"]
    w, h = tx["width"], tx["height"]
    assert im.size == (w, h)
    im = im.convert("RGBA")
    out = bytearray()
    cw, ch = w, h
    cur = im
    for lvl in range(tx["mips"]):
        buf = io.BytesIO()
        cur.save(buf, format="DDS", pixel_format="DXT5")
        raw = buf.getvalue()[128:]
        bw = max(1, (cw + 3) // 4)
        bh = max(1, (ch + 3) // 4)
        assert len(raw) == bw * bh * 16
        if ch >= 16:
            cut_rows = ((ch * 320 // 512) + 3) // 4
            cut = cut_rows * bw * 16
            raw = raw[:cut] + orig_pix[len(out) + cut:len(out) + len(raw)]
        out.extend(raw)
        if cw == 1 and ch == 1:
            break
        cw, ch = max(1, cw // 2), max(1, ch // 2)
        cur = im.resize((cw, ch), Image.Resampling.LANCZOS)
    assert len(out) == len(orig_pix)
    return bytes(out)


def diff_to_sparse_spans(orig: bytes, new: bytes, base_offset: int = 0, merge_gap: int = 32) -> list:
    """Vectorized NumPy sparse diff: 1000x faster than Python byte loop on multi-MB .e/.bmd files!"""
    assert len(orig) == len(new)
    a = np.frombuffer(orig, dtype=np.uint8)
    b = np.frombuffer(new, dtype=np.uint8)
    idx = np.nonzero(a != b)[0]
    if len(idx) == 0:
        return []
    # Split wherever gap between consecutive differing byte indices > merge_gap
    gaps = np.diff(idx)
    splits = np.nonzero(gaps > merge_gap)[0]
    starts = np.concatenate(([0], splits + 1))
    ends = np.concatenate((splits, [len(idx) - 1]))
    spans = []
    for s_i, e_i in zip(starts, ends):
        s = int(idx[s_i])
        e = int(idx[e_i]) + 1
        spans.append((base_offset + s, new[s:e]))
    return spans


def pack_sparse_delta(spans: list) -> bytes:
    """Pack sparse delta binary stream: >I count, then for each span: >QI (uint64 offset, uint32 length) + payload."""
    spans_sorted = sorted(spans, key=lambda x: x[0])
    # Assert strictly non-overlapping
    end = 0
    buf = bytearray(struct.pack(">I", len(spans_sorted)))
    for off, payload in spans_sorted:
        assert off >= end, f"Overlapping delta span at {off} < {end}"
        buf.extend(struct.pack(">QI", off, len(payload)))
        buf.extend(payload)
        end = off + len(payload)
    return bytes(buf)


def sha256_file_stream(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    os.makedirs(OUT_EBOOT_DIR, exist_ok=True)
    cm = json.load(open(PS3_CHARMAP, encoding="utf-8"))
    ch2code = {v["char"]: int(k, 16) for k, v in cm["code_to_entry"].items()}
    inv = json.load(open(PS3_INV_JSON, encoding="utf-8"))
    inv_map = {e["norm"]: e for e in inv["entries"]}
    audit01 = json.load(open(AUDIT_01, encoding="utf-8"))

    # 1. Load all 16,892 filled PS3 translations (strictly read-only!)
    merged = {}
    for name in ("exact.json", "fuzzy.json", "priority.json", "retranslate.json", "other.json"):
        for r in json.load(open(os.path.join(PS3_TRANS_DIR, name), encoding="utf-8")):
            k = parse_sid(r["stable_id"])
            zh = r.get("zh", "")
            if k not in merged or (not merged[k] and zh):
                merged[k] = zh
    filled = {k: v for k, v in merged.items() if v}
    assert len(filled) == 16892, f"Expected 16892 filled rows, got {len(filled)}"

    eboot_btx_repls = defaultdict(dict)
    file_btx_repls = defaultdict(lambda: defaultdict(dict))
    for (fn, bi, rid), zh in filled.items():
        if fn == "eboot.elf":
            eboot_btx_repls[bi][rid] = zh
        else:
            file_btx_repls[fn][bi][rid] = zh

    # 2. Patch EBOOT.elf & re-sign EBOOT.BIN (verified round-trip!)
    print("=== 1. PATCHING PS3 EBOOT.elf & RE-SIGNING EBOOT.BIN ===")
    elf_orig = open(ELF_ORIG, "rb").read()
    elf_patched, eboot_summary = patch_ps3_eboot(elf_orig, eboot_btx_repls, ch2code)
    patched_elf_path = os.path.join(OUT_EBOOT_DIR, "EBOOT_patched.elf")
    patched_bin_path = os.path.join(OUT_EBOOT_DIR, "EBOOT.BIN")
    verify_elf_path = os.path.join(OUT_EBOOT_DIR, "EBOOT_verify_rt.elf")
    open(patched_elf_path, "wb").write(elf_patched)
    resign_info = resign_eboot_elf(patched_elf_path, patched_bin_path, verify_elf_path)
    eboot_spans = diff_to_sparse_spans(elf_orig, elf_patched, base_offset=0, merge_gap=32)
    eboot_delta_bytes = pack_sparse_delta(eboot_spans)
    print(f"  EBOOT.elf patched: {eboot_summary['btx_patched_blobs']} BTX blobs, 12 char names, {eboot_summary['ext_items_inplace']}+{len(eboot_summary['ext_items_retargeted'])} ext items, {eboot_summary['menu_top_bar_items_shifted']} menu top-bar shifts")
    print(f"  EBOOT.BIN resigned & verified round-trip SHA-256: {resign_info['roundtrip_elf_exact_match']} | sparse delta={len(eboot_delta_bytes):,} B ({len(eboot_spans)} spans)")

    # 3. Group ALL texture replacements by container
    tex_by_file = defaultdict(list)
    for item in audit01["texture_plan"]["entries"]:
        tex_by_file[item["ps3_container"]].append(item)

    # 4. Patch all modified archive entries (text + textures + fonts) and collect sparse archive spans!
    print("\n=== 2. PATCHING ALL ARCHIVE ENTRIES (BTX + 79 TEXTURES + 2 HAND-DRAWN FONTS) ===")
    archive_spans = defaultdict(list)  # archive_name -> [(abs_off, bytes)]
    modified_entries_manifest = []
    mode_counts = defaultdict(int)
    reclaim_details = []
    tex_max_err = 0.0
    tex_encoded_cnt = 0

    all_mod_files = sorted(set(file_btx_repls.keys()) | set(tex_by_file.keys()) | {"p1.fnt", "p1_g.fnt"})
    for fn in all_mod_files:
        e = inv_map[fn]
        arc = e["archive"]
        base_off = e["offset"]
        orig_bytes = read_ps3_entry(inv_map, fn)

        if fn in ("p1.fnt", "p1_g.fnt"):
            new_fnt = open(NEW_P1 if fn == "p1.fnt" else NEW_P1G, "rb").read()
            assert len(new_fnt) <= len(orig_bytes), f"{fn} grew past retail size!"
            # Pad with zeros to exact retail slot size AND update TOC 4-byte size entry in root.files!
            padded = new_fnt + b"\x00" * (len(orig_bytes) - len(new_fnt))
            archive_spans[arc].append((base_off, padded))
            # Find TOC entry offset for fn in root.files to update its 4-byte size field!
            with open(os.path.join(PS3_ARCHIVES, arc), "rb") as af:
                magic, total_sz, cnt, _ = struct.unpack(">4sIII", af.read(16))
                toc_updated = False
                for ti in range(cnt):
                    toc_pos = 16 + ti * 0x30
                    af.seek(toc_pos)
                    raw_nm, toff, tsz = struct.unpack(">32sII8x", af.read(0x30))
                    nm_norm = raw_nm.split(b"\x00", 1)[0].decode("ascii").replace("\\", "/").lower()
                    if nm_norm == fn:
                        assert toff == base_off and tsz == len(orig_bytes)
                        archive_spans[arc].append((toc_pos + 36, struct.pack(">I", len(new_fnt))))
                        toc_updated = True
                        break
                assert toc_updated, f"TOC entry not found for {fn}"
            modified_entries_manifest.append({
                "archive": arc, "file": fn, "offset": base_off,
                "orig_size": len(orig_bytes), "new_size": len(new_fnt),
                "new_sha256": sha256_bytes(new_fnt), "kind": "font"
            })
            print(f"  [FONT] {arc}:{fn} -> {len(new_fnt):,} B (retail {len(orig_bytes):,} B, TOC size updated)")
            continue

        buf = bytearray(orig_bytes)
        kinds = []

        # (A) Apply BTX text replacements
        if fn in file_btx_repls:
            kinds.append("text")
            btx_list, _ = scan_btx_strict(orig_bytes)
            for bi, repls in sorted(file_btx_repls[fn].items()):
                rep = patch_btx_zero_delta(buf, btx_list[bi]["offset"], repls, ch2code)
                mode_counts[rep["mode"]] += 1
                if rep["mode"] != "MODE_A_INPLACE":
                    reclaim_details.append({"file": fn, "blob": bi, **rep})

        # (B) Apply NTX3 texture replacements
        if fn in tex_by_file:
            kinds.append("texture")
            texs = find_ps3_textures(orig_bytes)
            for item in tex_by_file[fn]:
                ti = item["ps3_idx"]
                tx = texs[ti]
                p0 = tx["offset"] + tx["pix_offset"]
                orig_pix = orig_bytes[p0:p0 + tx["pix_size"]]
                im_in = Image.open(item["src"]).convert("RGBA")
                if item.get("preserve_menu"):
                    enc = encode_ntx3_preserve_lower_menu(im_in, tx, orig_pix)
                else:
                    enc = encode_ntx3_dxt(im_in, tx)
                assert len(enc) == tx["pix_size"], f"{fn}[{ti}] encoded {len(enc)} != {tx['pix_size']}"
                buf[p0:p0 + tx["pix_size"]] = enc
                # Immediate decode & visual-error verification!
                im_out = decode_ntx3_level0(bytes(buf), tx)
                if item.get("preserve_menu"):
                    # Compare top 320px (localized logo region) against input, and bottom 192px byte-for-byte against original!
                    im_in_top = im_in.crop((0, 0, tx["width"], 320))
                    im_out_top = im_out.crop((0, 0, tx["width"], 320))
                    err = max(ImageStat.Stat(ImageChops.difference(im_out_top.convert("RGBa"), im_in_top.convert("RGBa"))).mean)
                    bw = (tx["width"] + 3) // 4
                    cut = ((320 + 3) // 4) * bw * 16
                    assert enc[cut:bw * ((tx["height"] + 3) // 4) * 16] == orig_pix[cut:bw * ((tx["height"] + 3) // 4) * 16], "title.bmd[13] lower menu bytes altered!"
                else:
                    err = max(ImageStat.Stat(ImageChops.difference(im_out.convert("RGBa"), im_in.convert("RGBa"))).mean)
                assert err < 12.0, f"Texture decode error too high ({err:.2f}) on {fn}[{ti}]"
                tex_max_err = max(tex_max_err, err)
                tex_encoded_cnt += 1

        new_bytes = bytes(buf)
        assert len(new_bytes) == len(orig_bytes), f"{fn} size changed!"
        spans = diff_to_sparse_spans(orig_bytes, new_bytes, base_offset=base_off, merge_gap=32)
        archive_spans[arc].extend(spans)
        modified_entries_manifest.append({
            "archive": arc, "file": fn, "offset": base_off,
            "orig_size": len(orig_bytes), "new_size": len(new_bytes),
            "new_sha256": sha256_bytes(new_bytes), "kind": "+".join(kinds)
        })

    print(f"  Modified archive entries: {len(modified_entries_manifest)} across {sorted(archive_spans.keys())}")
    print(f"  Event BTX modes: {dict(mode_counts)} | 7-lang zero-delta reclaims: {len(reclaim_details)}")
    for rd in reclaim_details:
        print(f"    [RECLAIM] {rd['file']}#{rd['blob']} orig_avail={rd['orig_avail']} -> new_pool={rd['new_pool_len']} (0-byte container delta!)")
    print(f"  Textures encoded & verified: {tex_encoded_cnt}/79 | max mean RGBa channel err: {tex_max_err:.3f}")

    # 5. Compute source archive sizes & quick header digests + write compact ps3_delta.zip!
    print("\n=== 3. PACKING COMPACT SPARSE ps3_delta.zip ===")
    arc_manifest = {}
    with zipfile.ZipFile(OUT_DELTA_ZIP, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.writestr("eboot.elf.delta", eboot_delta_bytes)
        for arc in sorted(archive_spans.keys()):
            arc_path = os.path.join(PS3_ARCHIVES, arc)
            arc_size = os.path.getsize(arc_path)
            delta_bin = pack_sparse_delta(archive_spans[arc])
            zf.writestr(f"{arc}.delta", delta_bin)
            # Store header (first 64KB) SHA-256 + exact file size for fast strict source validation!
            hdr64k = open(arc_path, "rb").read(65536)
            arc_manifest[arc] = {
                "size": arc_size,
                "header_64k_sha256": sha256_bytes(hdr64k),
                "span_count": len(archive_spans[arc]),
                "delta_raw_bytes": len(delta_bin),
            }
            print(f"  {arc:16s}: {len(archive_spans[arc]):5d} spans | raw delta={len(delta_bin)/1024/1024:6.2f} MB")

        manifest = {
            "version": "PS3-JP-Reprise-ZHCN-v1.0",
            "title_id": "BLJS10023",
            "eboot": {
                "retail_bin_size": os.path.getsize(r"D:\Trusty Bell - Chopin no Yume Reprise (Japan)\Trusty Bell - Chopin no Yume Reprise (Japan)\PS3_GAME\USRDIR\EBOOT.BIN"),
                "retail_bin_sha256": sha256_file_stream(r"D:\Trusty Bell - Chopin no Yume Reprise (Japan)\Trusty Bell - Chopin no Yume Reprise (Japan)\PS3_GAME\USRDIR\EBOOT.BIN"),
                "retail_elf_size": len(elf_orig),
                "retail_elf_sha256": sha256_bytes(elf_orig),
                "patched_elf_sha256": resign_info["elf_sha256"],
                "delta_entry": "eboot.elf.delta",
            },
            "archives": arc_manifest,
            "modified_entries_count": len(modified_entries_manifest),
            "modified_entries": modified_entries_manifest,
        }
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))

    zip_mb = os.path.getsize(OUT_DELTA_ZIP) / 1024 / 1024
    print(f"Saved {OUT_DELTA_ZIP} ({zip_mb:.2f} MB compressed!)")

    report = {
        "eboot_summary": eboot_summary,
        "eboot_resign": resign_info,
        "btx_modes": dict(mode_counts),
        "reclaim_details": reclaim_details,
        "textures_encoded": tex_encoded_cnt,
        "textures_max_err": round(tex_max_err, 3),
        "modified_entries_count": len(modified_entries_manifest),
        "delta_zip_path": OUT_DELTA_ZIP,
        "delta_zip_bytes": os.path.getsize(OUT_DELTA_ZIP),
        "delta_zip_sha256": sha256_file_stream(OUT_DELTA_ZIP),
    }
    json.dump(report, open(OUT_REPORT, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"Saved {OUT_REPORT}")


if __name__ == "__main__":
    main()
