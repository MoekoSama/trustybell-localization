"""Deep binary & structural analysis of JP Xbox 360 default.xex:
- Compares shipped compressed default.xex vs unpacked default_jp_unpacked.xex
- Parses XEX2 header, optional headers, security info, page descriptors
- Parses embedded PE header and every PE section (.text, .rdata, .data, etc.) + trailing slack
- Locates all 23 BTX blobs, their VA, owning section, all 7 language sub-blocks, and exact byte sizes
- Scans for direct 32-bit pointers and PowerPC lis+addi/ori references to BTX blobs and font/asset strings
"""
import hashlib
import json
import os
import struct
import sys

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from btx_strict import scan_btx_strict

XEX_SHIPPED = r"d:\Trusty Bell - Chopin no Yume (Japan)\default.xex"
XEX_UNPACKED = r"e:\Gemini\trustybell_analysis\work\default_jp_unpacked.xex"
OUT_JSON = r"e:\Gemini\trustybell_analysis\output\porting_audit\xex_btx_and_sections_analysis.json"


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for ch in iter(lambda: f.read(65536), b""):
            h.update(ch)
    return h.hexdigest()


def parse_xex2_header(data: bytes) -> dict:
    magic, mod_flags, pe_data_off, reserved, sec_off, opt_count = struct.unpack_from(">4sIIIII", data, 0)
    assert magic == b"XEX2", f"Not XEX2: {magic!r}"
    opt_headers = {}
    for i in range(opt_count):
        key, val = struct.unpack_from(">II", data, 24 + i * 8)
        opt_headers[f"0x{key:08X}"] = val

    # Parse File Format Info (0x000003FF)
    fmt_info = {}
    if "0x000003FF" in opt_headers:
        fo = opt_headers["0x000003FF"]
        fsize, enc_type, comp_type = struct.unpack_from(">IHH", data, fo)
        fmt_info = {
            "offset": hex(fo),
            "size": fsize,
            "encryption_type": enc_type,
            "encryption_name": {0: "NONE", 1: "NORMAL"}.get(enc_type, f"UNK_{enc_type}"),
            "compression_type": comp_type,
            "compression_name": {0: "NONE", 1: "BASIC_BLOCKS", 2: "NORMAL_LZX", 3: "DELTA"}.get(comp_type, f"UNK_{comp_type}"),
        }
        if comp_type == 1:
            runs = []
            for p in range(fo + 8, fo + fsize, 8):
                ds, zs = struct.unpack_from(">II", data, p)
                runs.append({"data_size": ds, "zero_size": zs})
            fmt_info["basic_block_runs"] = runs
        elif comp_type == 2:
            win_size, blk_size = struct.unpack_from(">II", data, fo + 8)
            fmt_info["lzx_window_size"] = win_size
            fmt_info["lzx_first_block_size"] = blk_size

    sec_len, img_size = struct.unpack_from(">II", data, sec_off)
    img_flags, load_addr = struct.unpack_from(">II", data, sec_off + 0x10C)
    region, media_types, page_desc_cnt = struct.unpack_from(">III", data, sec_off + 0x178)
    pages = []
    for i in range(page_desc_cnt):
        word = struct.unpack_from(">I", data, sec_off + 0x184 + i * 24)[0]
        pages.append({"kind": word & 0xF, "count_64k": word >> 4})

    exec_info = {}
    if "0x00040006" in opt_headers:
        eo = opt_headers["0x00040006"]
        media_id, version, base_ver, title_id, platform, exec_table, disc_num, disc_cnt, savegame_id = struct.unpack_from(">IIIIBBBB I", data, eo)
        exec_info = {
            "title_id": f"0x{title_id:08X}",
            "media_id": f"0x{media_id:08X}",
            "version": f"0x{version:08X}",
            "disc_num": disc_num,
            "disc_count": disc_cnt,
        }

    return {
        "file_size": len(data),
        "module_flags": hex(mod_flags),
        "pe_data_offset": pe_data_off,
        "pe_data_offset_hex": hex(pe_data_off),
        "security_offset_hex": hex(sec_off),
        "optional_header_count": opt_count,
        "load_address": load_addr,
        "load_address_hex": hex(load_addr),
        "image_size": img_size,
        "image_size_hex": hex(img_size),
        "entry_point_hex": hex(opt_headers.get("0x00010100", 0)),
        "stack_size_hex": hex(opt_headers.get("0x00020200", 0)),
        "region_hex": hex(region),
        "media_types_hex": hex(media_types),
        "format_info": fmt_info,
        "execution_info": exec_info,
        "page_descriptors": pages,
    }


def build_va_to_file_map(xex_hdr: dict, data: bytes):
    """Map unpacked XEX2 basic-block runs to (va_start, va_end, file_off) and parse PE sections."""
    pe_off = xex_hdr["pe_data_offset"]
    base_va = xex_hdr["load_address"]
    runs = xex_hdr["format_info"].get("basic_block_runs", [])
    # Reconstruct full virtual image for accurate VA lookup & PE parsing!
    # Also track mapping file_off -> va!
    segments = []
    cur_va = base_va
    cur_fo = pe_off
    for r in runs:
        ds, zs = r["data_size"], r["zero_size"]
        if ds > 0:
            segments.append((cur_fo, cur_fo + ds, cur_va, cur_va + ds))
            cur_fo += ds
            cur_va += ds
        cur_va += zs

    def file_off_to_va(fo: int):
        for f0, f1, v0, v1 in segments:
            if f0 <= fo < f1:
                return v0 + (fo - f0)
        return None

    def va_to_file_off(va: int):
        for f0, f1, v0, v1 in segments:
            if v0 <= va < v1:
                return f0 + (va - v0)
        return None

    # Parse PE header at pe_off
    assert data[pe_off:pe_off + 2] == b"MZ", f"No MZ at 0x{pe_off:x}"
    e_lfanew = struct.unpack_from("<I", data, pe_off + 0x3C)[0]
    pe_sig_off = pe_off + e_lfanew
    assert data[pe_sig_off:pe_sig_off + 4] == b"PE\x00\x00"
    machine, nsec, ts, ptr_sym, nsym, opt_sz, chars = struct.unpack_from("<HHIIIHH", data, pe_sig_off + 4)
    sec_tbl_off = pe_sig_off + 24 + opt_sz
    sections = []
    for i in range(nsec):
        so = sec_tbl_off + i * 40
        raw_name = data[so:so + 8].split(b"\x00", 1)[0].decode("ascii", "replace")
        vsize, rva, rsize, ptr_raw, _, _, _, _, schars = struct.unpack_from("<IIIIIIHHI", data, so + 8)
        va = base_va + rva
        fo = va_to_file_off(va)
        # Count trailing zero bytes inside raw data if mapped
        trailing_zeros = 0
        if fo is not None and rsize > 0:
            end_fo = min(len(data), fo + rsize)
            p = end_fo - 1
            while p >= fo and data[p] == 0:
                trailing_zeros += 1
                p -= 1
        sections.append({
            "name": raw_name,
            "va_hex": hex(va),
            "va": va,
            "rva_hex": hex(rva),
            "virtual_size": vsize,
            "raw_size": rsize,
            "file_off_hex": hex(fo) if fo is not None else None,
            "file_off": fo,
            "characteristics_hex": hex(schars),
            "is_exec": bool(schars & 0x20000000),
            "is_write": bool(schars & 0x80000000),
            "trailing_zero_bytes_in_raw": trailing_zeros,
        })
    return segments, sections, file_off_to_va, va_to_file_off


def scan_ppc_va_refs(data: bytes, text_sec: dict, target_vas: set):
    """Find PPC lis rD, hi + addi/ori rA, rD, lo references in .text to any VA in target_vas."""
    fo0 = text_sec["file_off"]
    va0 = text_sec["va"]
    sz = text_sec["raw_size"]
    if fo0 is None or sz == 0:
        return {}
    # Precompute hi16 for lis (both signed-addi hi and unsigned-ori hi)
    want_hi_signed = {}
    want_hi_unsigned = {}
    for va in target_vas:
        lo_s = va & 0xFFFF
        hi_s = ((va >> 16) + (1 if lo_s >= 0x8000 else 0)) & 0xFFFF
        want_hi_signed.setdefault(hi_s, []).append(va)
        want_hi_unsigned.setdefault((va >> 16) & 0xFFFF, []).append(va)

    hits = {va: [] for va in target_vas}
    # Linear 4-byte scan tracking recent lis per reg (window of 16 instructions)
    recent_lis = {}  # reg -> (idx, hi16)
    n_insns = sz // 4
    for idx in range(n_insns):
        insn = struct.unpack_from(">I", data, fo0 + idx * 4)[0]
        op = insn >> 26
        if op == 15:  # addis rD, rA, SIMM -> lis when rA == 0
            rD = (insn >> 21) & 31
            rA = (insn >> 16) & 31
            imm = insn & 0xFFFF
            if rA == 0 and (imm in want_hi_signed or imm in want_hi_unsigned):
                recent_lis[rD] = (idx, imm)
            elif rD in recent_lis:
                del recent_lis[rD]
        elif op == 14:  # addi rD, rA, SIMM
            rD = (insn >> 21) & 31
            rA = (insn >> 16) & 31
            simm = insn & 0xFFFF
            if rA in recent_lis:
                l_idx, hi = recent_lis[rA]
                if idx - l_idx <= 16:
                    s_off = simm - 0x10000 if simm >= 0x8000 else simm
                    va = ((hi << 16) + s_off) & 0xFFFFFFFF
                    if va in hits:
                        hits[va].append({"kind": "ppc_lis_addi", "lis_va": hex(va0 + l_idx * 4), "use_va": hex(va0 + idx * 4), "reg": rA})
            if rD in recent_lis and rD != rA:
                del recent_lis[rD]
        elif op == 24:  # ori rA, rS, UIMM
            rS = (insn >> 21) & 31
            rA = (insn >> 16) & 31
            uimm = insn & 0xFFFF
            if rS in recent_lis:
                l_idx, hi = recent_lis[rS]
                if idx - l_idx <= 16:
                    va = ((hi << 16) | uimm) & 0xFFFFFFFF
                    if va in hits:
                        hits[va].append({"kind": "ppc_lis_ori", "lis_va": hex(va0 + l_idx * 4), "use_va": hex(va0 + idx * 4), "reg": rS})
        elif op in (32, 34, 40, 42, 48, 50):  # lwz/lbz/lhz/etc. rD, d(rA)
            rA = (insn >> 16) & 31
            simm = insn & 0xFFFF
            if rA in recent_lis:
                l_idx, hi = recent_lis[rA]
                if idx - l_idx <= 16:
                    s_off = simm - 0x10000 if simm >= 0x8000 else simm
                    va = ((hi << 16) + s_off) & 0xFFFFFFFF
                    if va in hits:
                        hits[va].append({"kind": f"ppc_lis_load_op{op}", "lis_va": hex(va0 + l_idx * 4), "use_va": hex(va0 + idx * 4), "reg": rA})
    return hits


def main():
    shipped_data = open(XEX_SHIPPED, "rb").read()
    unpacked_data = open(XEX_UNPACKED, "rb").read()

    shipped_hdr = parse_xex2_header(shipped_data)
    unpacked_hdr = parse_xex2_header(unpacked_data)
    segments, sections, fo_to_va, va_to_fo = build_va_to_file_map(unpacked_hdr, unpacked_data)

    def find_section_for_va(va):
        for s in sections:
            if s["va"] <= va < s["va"] + max(s["virtual_size"], s["raw_size"]):
                return s["name"]
        return None

    # Locate all 23 BTX blobs in unpacked XEX
    blobs, rejected = scan_btx_strict(unpacked_data)
    blob_infos = []
    target_vas = set()
    for idx, b in enumerate(blobs):
        va = fo_to_va(b["offset"])
        sec_name = find_section_for_va(va) if va is not None else None
        target_vas.add(va)
        lang_breakdown = {}
        non_jpn_total_bytes = 0
        for lang in b["lang_order"]:
            sb = b["subblocks"][lang]
            sub_span = sb["sub_end"] - sb["q"]
            lang_breakdown[lang] = {
                "q_rel_hex": hex(sb["q"] - b["offset"]),
                "count": sb["count"],
                "avail_pool_bytes": sb["avail_pool_bytes"],
                "sub_total_bytes": sub_span,
                "field_0c": sb["field_0c"],
            }
            if lang != "JPN ":
                non_jpn_total_bytes += sub_span
        # Check gap after this blob to next blob (if contiguous)
        next_gap = None
        if idx + 1 < len(blobs):
            next_gap = blobs[idx + 1]["offset"] - (b["offset"] + b["size"])
        blob_infos.append({
            "blob_index": idx,
            "file_offset_hex": hex(b["offset"]),
            "va_hex": hex(va) if va is not None else None,
            "va": va,
            "section": sec_name,
            "btx_total_bytes": b["size"],
            "nlangs": b["nlangs"],
            "lang_order": b["lang_order"],
            "jpn_avail_pool_bytes": b["subblocks"]["JPN "]["avail_pool_bytes"] if "JPN " in b["subblocks"] else 0,
            "non_jpn_reclaimable_bytes_in_same_blob": non_jpn_total_bytes,
            "gap_to_next_btx_bytes": next_gap,
            "languages": lang_breakdown,
        })

    # Find interesting strings and their VAs
    keywords = [b"p1.fnt", b"p1_g.fnt", b"index.vmtoc", b"AppKeep.bmd", b"APPKEEP", b"FONT", b"GOTHIC", b"MESSAGE"]
    string_hits = {}
    for kw in keywords:
        found = []
        pos = unpacked_data.find(kw)
        while pos >= 0:
            va = fo_to_va(pos)
            # extract printable context
            s0 = pos
            while s0 > max(0, pos - 32) and 0x20 <= unpacked_data[s0 - 1] < 0x7F:
                s0 -= 1
            s1 = pos + len(kw)
            while s1 < min(len(unpacked_data), pos + 64) and 0x20 <= unpacked_data[s1] < 0x7F:
                s1 += 1
            ctx = unpacked_data[s0:s1].decode("ascii", "replace")
            if va is not None:
                found.append({"file_off_hex": hex(pos), "va_hex": hex(va), "va": va, "section": find_section_for_va(va), "text": ctx})
                if kw in (b"p1.fnt", b"p1_g.fnt", b"index.vmtoc", b"AppKeep.bmd"):
                    target_vas.add(va)
            pos = unpacked_data.find(kw, pos + 1)
            if len(found) >= 12:
                break
        string_hits[kw.decode("ascii")] = found

    # Direct 32-bit BE pointer scan in non-exec sections (.rdata/.data)
    direct_ptr_refs = {va: [] for va in target_vas}
    for s in sections:
        if s["is_exec"] or s["file_off"] is None or s["raw_size"] < 4:
            continue
        f0 = s["file_off"]
        for off in range(0, s["raw_size"] - 3, 4):
            val = struct.unpack_from(">I", unpacked_data, f0 + off)[0]
            if val in direct_ptr_refs:
                direct_ptr_refs[val].append({"section": s["name"], "ptr_va": hex(s["va"] + off), "ptr_file_off": hex(f0 + off)})

    # PPC lis+addi/ori scan in .text
    text_secs = [s for s in sections if s["name"] == ".text"]
    ppc_refs = scan_ppc_va_refs(unpacked_data, text_secs[0], target_vas) if text_secs else {}

    for bi in blob_infos:
        va = bi["va"]
        bi["direct_data_ptr_refs"] = direct_ptr_refs.get(va, [])
        bi["ppc_text_refs"] = ppc_refs.get(va, [])

    string_ref_summary = {}
    for k, items in string_hits.items():
        enriched = []
        for it in items:
            va = it["va"]
            enriched.append({
                "va_hex": it["va_hex"],
                "section": it["section"],
                "text": it["text"],
                "direct_ptr_refs": direct_ptr_refs.get(va, []),
                "ppc_text_refs": ppc_refs.get(va, []),
            })
        string_ref_summary[k] = enriched

    out = {
        "shipped_xex": {"path": XEX_SHIPPED, "sha256": sha256_file(XEX_SHIPPED), "header": shipped_hdr},
        "unpacked_xex": {"path": XEX_UNPACKED, "sha256": sha256_file(XEX_UNPACKED), "header": unpacked_hdr},
        "pe_sections": sections,
        "btx_count": len(blob_infos),
        "rejected_btx_magics": rejected,
        "btx_blobs": blob_infos,
        "key_string_refs": string_ref_summary,
    }
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    print(f"Shipped XEX: {shipped_hdr['file_size']} B ({shipped_hdr['format_info'].get('encryption_name')}/{shipped_hdr['format_info'].get('compression_name')})")
    print(f"Unpacked XEX: {unpacked_hdr['file_size']} B ({unpacked_hdr['format_info'].get('encryption_name')}/{unpacked_hdr['format_info'].get('compression_name')}), load_addr={unpacked_hdr['load_address_hex']}, image_size={unpacked_hdr['image_size_hex']}")
    print(f"PE sections ({len(sections)}):")
    for s in sections:
        print(f"  {s['name']:10s} VA={s['va_hex']} vsize={s['virtual_size']:9d} raw={s['raw_size']:9d} file={str(s['file_off_hex']):10s} zero_slack={s['trailing_zero_bytes_in_raw']}")
    print(f"\nBTX blobs ({len(blob_infos)}):")
    for bi in blob_infos:
        print(f"  #{bi['blob_index']:2d} sec={bi['section']:7s} VA={bi['va_hex']} total={bi['btx_total_bytes']:6d} nlangs={bi['nlangs']} jpn_avail={bi['jpn_avail_pool_bytes']:5d} other_langs={bi['non_jpn_reclaimable_bytes_in_same_blob']:6d} ptrs={len(bi['direct_data_ptr_refs'])} ppc={len(bi['ppc_text_refs'])}")
    print("\nKey strings:")
    for k in ("p1.fnt", "p1_g.fnt", "index.vmtoc", "AppKeep.bmd"):
        print(f"  {k}: {string_ref_summary.get(k, [])}")
    print(f"Saved {OUT_JSON}")


if __name__ == "__main__":
    main()
