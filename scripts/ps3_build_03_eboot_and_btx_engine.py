"""PS3 Build Stage 03: BTX zero-delta writer (Mode A strict-sequential + 7-lang reclaim for 3 tiny overflows)
and EBOOT.elf full patcher (23 BTX + 12 char names + 431 external items with pointer retargeting + UI anti-clipping + scetool resign).
"""
import hashlib
import json
import os
import struct
import subprocess
import sys

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from btx_strict import parse_btx_strict, scan_btx_strict
from build_charmap_and_audit_text import encode_text_to_bytes

SCETOOL_DIR = r"e:\Gemini\trustybell_analysis\work\ps3_tools\trueancestor\TrueAncestor_PKG_Repacker_2.10"
SCETOOL_EXE = os.path.join(SCETOOL_DIR, "tool", "scetool.exe")


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def patch_btx_zero_delta(data: bytearray, btx_offset: int, replacements: dict, ch2code: dict, reserve_tail_bytes: int = 0) -> dict:
    """Patch JPN subblock of a BTX blob in-place with 0-byte delta on the BTX container.
    - Uses strict-sequential (no-dedup) distinct addresses for every entry (v1.0.4 safety rule).
    - If new JPN pool fits in original JPN avail_pool_bytes (Mode A), touches ONLY JPN subblock (all other languages untouched!).
    - If new JPN pool exceeds JPN avail_pool_bytes AND nlangs > 1, reclaims space from unused EU/EN subblocks inside the SAME
      BTX container while keeping btx_size identical and all nlangs subblocks structurally valid for parse_btx_strict!
    Returns metadata including free_tail_abs (mapped file offset of unused JPN pool tail if any).
    """
    parsed = parse_btx_strict(bytes(data), btx_offset)
    jp = parsed["subblocks"]["JPN "]
    q = jp["q"]
    etab_start = q + jp["etab"]
    pool_start = jp["str_pool_start"]
    orig_avail = jp["avail_pool_bytes"]
    btx_end = btx_offset + parsed["size"]

    # Build strict-sequential JPN pool (no dedup!)
    new_pool = bytearray()
    new_offs = []
    ordered_ids = list(jp["entries"].keys())
    for rid in ordered_ids:
        if rid in replacements:
            eb = encode_text_to_bytes(replacements[rid], ch2code)
        else:
            eb = jp["entries"][rid]
        new_offs.append((rid, (pool_start - q) + len(new_pool)))
        new_pool.extend(eb)
        new_pool.append(0)

    mode = "MODE_A_INPLACE"
    if len(new_pool) + reserve_tail_bytes <= orig_avail:
        # Strict Mode A: touch ONLY JPN entry offsets & string pool!
        for i, (rid, rel_off) in enumerate(new_offs):
            e_pos = etab_start + 8 * i
            assert struct.unpack_from(">I", data, e_pos)[0] == rid
            struct.pack_into(">I", data, e_pos + 4, rel_off)
        data[pool_start:pool_start + len(new_pool)] = new_pool
        # Zero-fill unused tail inside JPN subblock (clean for optional pointer-retarget storage!)
        tail_start = pool_start + len(new_pool)
        tail_end = jp["sub_end"]
        data[tail_start:tail_end] = b"\x00" * (tail_end - tail_start)
        free_tail_abs = tail_start
        free_tail_len = tail_end - tail_start
    else:
        # 7-language zero-delta reclaim inside the SAME BTX container!
        assert parsed["nlangs"] > 1, f"Single-language BTX overflow at {hex(btx_offset)}: need {len(new_pool)} > {orig_avail}"
        assert parsed["lang_order"][0] == "JPN ", f"Expected JPN first, got {parsed['lang_order']}"
        mode = "MODE_B_RECLAIM_7LANG_ZERO_DELTA"
        # Snapshot all non-JPN subblock bytes BEFORE expanding JPN over the boundary!
        other_langs = parsed["lang_order"][1:]
        orig_other_bytes = {lg: bytes(data[parsed["subblocks"][lg]["q"]:parsed["subblocks"][lg]["sub_end"]]) for lg in other_langs}
        # Align JPN subblock end to 4 bytes
        new_jp_end = (pool_start + len(new_pool) + 3) & ~3
        new_jp_nxt = new_jp_end - q
        # Update JPN next offset + entry table + pool
        struct.pack_into(">I", data, q + 8, new_jp_nxt)
        for i, (rid, rel_off) in enumerate(new_offs):
            e_pos = etab_start + 8 * i
            assert struct.unpack_from(">I", data, e_pos)[0] == rid
            struct.pack_into(">I", data, e_pos + 4, rel_off)
        data[pool_start:pool_start + len(new_pool)] = new_pool
        data[pool_start + len(new_pool):new_jp_end] = b"\x00" * (new_jp_end - (pool_start + len(new_pool)))

        # First compute minimal valid size per other lang (header 0x14 + 8*count + 1-byte "\0" shared empty string, 4B aligned)
        min_sizes = []
        for lg in other_langs:
            sb = parsed["subblocks"][lg]
            ms = (0x14 + 8 * sb["count"] + 4) & ~3
            min_sizes.append(ms)
        total_min = sum(min_sizes)
        rem_avail = btx_end - new_jp_end
        assert rem_avail >= total_min, f"Not enough space in 7-lang BTX at {hex(btx_offset)}: rem={rem_avail} < min={total_min}"

        # Pack intact copies of as many non-JPN languages as fit, and compact minimal valid subblocks for the rest!
        cur = new_jp_end
        for idx_o, lg in enumerate(other_langs):
            sb = parsed["subblocks"][lg]
            is_last = (idx_o == len(other_langs) - 1)
            orig_bytes = orig_other_bytes[lg]
            need_after = sum(min_sizes[idx_o + 1:])
            if cur + len(orig_bytes) + need_after <= btx_end:
                # Preserve this language subblock verbatim!
                blk = bytearray(orig_bytes)
                if is_last:
                    # Last subblock next = 0 (or exact remaining)
                    struct.pack_into(">I", blk, 8, 0)
                    data[cur:cur + len(blk)] = blk
                    if cur + len(blk) < btx_end:
                        data[cur + len(blk):btx_end] = b"\x00" * (btx_end - (cur + len(blk)))
                    cur = btx_end
                else:
                    nxt_sz = (len(blk) + 3) & ~3
                    struct.pack_into(">I", blk, 8, nxt_sz)
                    data[cur:cur + len(blk)] = blk
                    if nxt_sz > len(blk):
                        data[cur + len(blk):cur + nxt_sz] = b"\x00" * (nxt_sz - len(blk))
                    cur += nxt_sz
            else:
                # Build minimal structurally valid subblock (every entry points to a valid NUL string at pool start!)
                cnt = sb["count"]
                etab_rel = 0x14
                pool_rel = etab_rel + 8 * cnt
                blk_sz = (pool_rel + 4) & ~3
                blk = bytearray(blk_sz)
                blk[0:4] = lg.encode("ascii")
                struct.pack_into(">IIII", blk, 4, etab_rel, 0 if is_last else blk_sz, sb["field_0c"], cnt)
                for ei, erid in enumerate(sb["entries"].keys()):
                    struct.pack_into(">II", blk, etab_rel + 8 * ei, erid, pool_rel)
                data[cur:cur + blk_sz] = blk
                if is_last and cur + blk_sz < btx_end:
                    data[cur + blk_sz:btx_end] = b"\x00" * (btx_end - (cur + blk_sz))
                    cur = btx_end
                else:
                    cur += blk_sz
        free_tail_abs = new_jp_end
        free_tail_len = 0

    # Strict self-verification on patched BTX blob!
    verify = parse_btx_strict(bytes(data), btx_offset)
    assert verify["size"] == parsed["size"], "BTX total size changed!"
    assert verify["nlangs"] == parsed["nlangs"], "BTX nlangs changed!"
    for rid, zh in replacements.items():
        expected = encode_text_to_bytes(zh, ch2code)
        assert verify["subblocks"]["JPN "]["entries"][rid] == expected, f"Readback mismatch rid={rid}"
    return {
        "mode": mode,
        "btx_offset": hex(btx_offset),
        "orig_avail": orig_avail,
        "new_pool_len": len(new_pool),
        "free_tail_abs": free_tail_abs,
        "free_tail_len": free_tail_len,
    }


def resign_eboot_elf(elf_path: str, out_bin: str, verify_elf_path: str) -> dict:
    """Encrypt patched EBOOT.elf -> EBOOT.BIN with exact retail Disc SELF flags & verify byte-exact decrypt round-trip."""
    orig_sha = sha256_bytes(open(elf_path, "rb").read())
    cmd = [
        SCETOOL_EXE,
        "--sce-type=SELF",
        "--compress-data=FALSE",
        "--skip-sections=TRUE",
        "--key-revision=01",
        "--self-auth-id=1010000001000003",
        "--self-vendor-id=01000002",
        "--self-type=APP",
        "--self-app-version=0001000000000000",
        "--self-fw-version=0002004100000000",
        "--self-add-shdrs=TRUE",
        "--self-ctrl-flags=0000000000000000000000000000000000000000000000000000000000000000",
        "--self-cap-flags=00000000000000000000000000000000000000000000003B0000000100040000",
        "--encrypt", elf_path, out_bin,
    ]
    r1 = subprocess.run(cmd, cwd=SCETOOL_DIR, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r1.returncode != 0:
        raise RuntimeError(f"scetool encrypt failed: {r1.stdout}\n{r1.stderr}")
    r2 = subprocess.run([SCETOOL_EXE, "-d", out_bin, verify_elf_path], cwd=SCETOOL_DIR, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r2.returncode != 0:
        raise RuntimeError(f"scetool decrypt verify failed: {r2.stdout}\n{r2.stderr}")
    rt_sha = sha256_bytes(open(verify_elf_path, "rb").read())
    assert rt_sha == orig_sha, f"Re-signed EBOOT.BIN round-trip ELF SHA-256 mismatch: {rt_sha} != {orig_sha}"
    return {
        "elf_sha256": orig_sha,
        "eboot_bin_size": os.path.getsize(out_bin),
        "eboot_bin_sha256": sha256_bytes(open(out_bin, "rb").read()),
        "roundtrip_elf_exact_match": True,
    }


def patch_ps3_eboot(elf_bytes: bytes, eboot_btx_repls: dict, ch2code: dict) -> tuple[bytes, dict]:
    """Apply ALL PS3 EBOOT.elf patches:
    1. All 23 BTX blocks (Mode A strict-sequential, 0 overflow!)
    2. 12-character independent name table (0x494610..0x49469A)
    3. All 431 external item names via 0x778c88 pointer table (426 in-place + 5 short slots retargeted to Blob 14 unused JPN tail!)
    4. Non-BTX 16 shop names (0x494728..0x494828) & Reprise titles (0x4a0d38, 0x4a0e18)
    5. UI anti-clipping layout fixes:
       - Status HP width (0x45156c): 40 -> 80 (prevents '生命' clipping!)
       - Save combined-level X (0x467cac): 240.0 -> 216.0 (prevents 2-digit level crossing thumbnail!)
       - Save hints (0x467a84..0x467c54, y in 23/43): x -> x - 16.0
       - All 9 JPN menu top-bar hints (0x44ffac..0x455274): x -> x - shift (16 or 10)
    """
    data = bytearray(elf_bytes)
    blobs, _ = scan_btx_strict(elf_bytes)
    assert len(blobs) == 23, f"Expected 23 EBOOT BTX blobs, got {len(blobs)}"

    # 1. Patch all 23 BTX blobs!
    btx_reports = {}
    for bi, b in enumerate(blobs):
        repls = eboot_btx_repls.get(bi, {})
        if not repls:
            continue
        rep = patch_btx_zero_delta(data, b["offset"], repls, ch2code)
        assert rep["mode"] == "MODE_A_INPLACE", f"EBOOT Blob {bi} unexpectedly needed reclaim!"
        btx_reports[bi] = rep

    # 2. Patch 12-character independent name table @ 0x494610..0x49469A!
    char_names_12 = [
        (0x494610, "アレグレット", "阿雷格雷托"),
        (0x494620, "ポルカ", "波尔卡"),
        (0x494628, "ビート", "比特"),
        (0x494630, "ショパン", "肖邦"),
        (0x494640, "ビオラ", "薇奥拉"),
        (0x494648, "サルサ", "萨尔萨"),
        (0x494650, "ジルバ", "吉尔巴"),
        (0x494658, "ファルセット", "法尔塞托"),
        (0x494668, "クラベス", "克拉维斯"),
        (0x494678, "マーチ", "玛奇"),
        (0x494680, "クレッシェンド", "克雷森多"),
        (0x494690, "セレナーデ", "塞蕾娜德"),
    ]
    char_log = []
    for off, jp, zh in char_names_12:
        z = elf_bytes.find(b"\x00", off, off + 32)
        assert elf_bytes[off:z].decode("cp932") == jp, f"Char name mismatch at {hex(off)}"
        nxt = z + 1
        while elf_bytes[nxt] == 0:
            nxt += 1
        cap = nxt - off - 1
        eb = encode_text_to_bytes(zh, ch2code)
        assert len(eb) <= cap, f"Char {zh} ({len(eb)} B) > cap {cap} at {hex(off)}"
        data[off:off + cap + 1] = eb + b"\x00" * (cap + 1 - len(eb))
        char_log.append({"off": hex(off), "jp": jp, "zh": zh, "bytes": len(eb), "cap": cap})

    # 3. Patch ALL 431 external item names via 0x778c88 pointer table!
    #    Use Blob 14's unused mapped JPN pool tail for the 5 short-slot retargets!
    b14_repls = eboot_btx_repls.get(14, {})
    tail_cursor = (btx_reports[14]["free_tail_abs"] + 7) & ~7
    tail_limit = blobs[14]["subblocks"]["JPN "]["sub_end"]
    ptab = 0x778c88
    ext_inplace = 0
    ext_retargeted = []
    for k in range(431):
        va = struct.unpack_from(">I", elf_bytes, ptab + 4 * k)[0]
        foff = va - 0x10000
        z = elf_bytes.find(b"\x00", foff, foff + 128)
        nxt = z + 1
        while nxt < foff + 128 and elf_bytes[nxt] == 0:
            nxt += 1
        cap = nxt - foff - 1
        zh = b14_repls.get(k)
        if not zh:
            continue
        eb = encode_text_to_bytes(zh, ch2code)
        if len(eb) <= cap:
            data[foff:foff + cap + 1] = eb + b"\x00" * (cap + 1 - len(eb))
            ext_inplace += 1
        else:
            # Retarget pointer to Blob 14 unused mapped tail (VA = file_off + 0x10000)!
            need = len(eb) + 1
            assert tail_cursor + need <= tail_limit, f"Blob 14 tail exhausted for item #{k}"
            data[tail_cursor:tail_cursor + need] = eb + b"\x00"
            new_va = tail_cursor + 0x10000
            struct.pack_into(">I", data, ptab + 4 * k, new_va)
            ext_retargeted.append({
                "item_id": k,
                "ptr_off": hex(ptab + 4 * k),
                "old_va": hex(va),
                "new_va": hex(new_va),
                "zh": zh,
                "bytes": len(eb),
            })
            tail_cursor = (tail_cursor + need + 3) & ~3

    # 4. Patch non-BTX 16 shop names @ 0x494728 + non-BTX Reprise title @ 0x4a0d38 / 0x4a0e18 + stray 'アレグレッド' @ 0x4a10b8!
    shop_patched = 0
    for si in range(16):
        off = 0x494728 + si * 16
        z = elf_bytes.find(b"\x00", off, off + 16)
        if z > off and elf_bytes[off:z].decode("cp932", "ignore").startswith("ショップ"):
            zh = f"商店{si + 1}"
            eb = encode_text_to_bytes(zh, ch2code)
            assert len(eb) <= 15
            data[off:off + 16] = eb + b"\x00" * (16 - len(eb))
            shop_patched += 1

    extra_literals = [
        (0x4a0d38, "Trusty Bell ～ショパンの夢～", "信赖铃音 ～肖邦之梦～"),
        (0x4a0e18, "Trusty Bell ～ショパンの夢～\nルプリーズ", "信赖铃音 ～肖邦之梦～\n再奏"),
        (0x4a10b8, "アレグレッド", "阿雷格雷托"),
    ]
    for off, jp, zh in extra_literals:
        z = elf_bytes.find(b"\x00", off, off + 64)
        assert elf_bytes[off:z].decode("cp932") == jp, f"Literal mismatch at {hex(off)}"
        eb = encode_text_to_bytes(zh, ch2code)
        assert len(eb) <= (z - off), f"Literal {zh} > {z - off} at {hex(off)}"
        data[off:z + 1] = eb + b"\x00" * ((z - off + 1) - len(eb))

    # 5. UI anti-clipping & screen-spacing patches!
    ui_patches = []
    # (A) Status HP width: 0x45155c row = (200, 59, 790, 130, 40, 40, 0, 40, -1, 1) -> widen w 40 -> 80!
    hp_row = struct.unpack_from(">10i", elf_bytes, 0x45155c)
    assert hp_row == (200, 59, 790, 130, 40, 40, 0, 40, -1, 1), f"Unexpected PS3 HP row: {hp_row}"
    struct.pack_into(">i", data, 0x45155c + 16, 80)
    ui_patches.append({"group": "status_hp_width", "off": hex(0x45155c + 16), "old": 40, "new": 80})

    # (B) Save-slot combined level X coordinate: 0x467c94 + 24 = 0x467cac: 240.0 -> 216.0!
    save_lvl = struct.unpack_from(">14f", elf_bytes, 0x467c94)
    assert save_lvl == (30.0, 5.0, 620.0, 115.0, 30.0, 50.0, 240.0, 50.0, 620.0, 10.0, 620.0, 65.0, 30.0, 10.0)
    struct.pack_into(">f", data, 0x467c94 + 24, 216.0)
    ui_patches.append({"group": "save_level_x", "off": hex(0x467c94 + 24), "old": 240.0, "new": 216.0})

    # (C) Save hints float table (0x467a84..0x467c54, y in 23.0/43.0): shift X left by 16.0!
    save_hint_cnt = 0
    for off in range(0x467a84, 0x467c5c, 8):
        x, y = struct.unpack_from(">ff", elf_bytes, off)
        assert y in (23.0, 43.0) and 16.0 < x < 1000.0, f"Unexpected save hint at {hex(off)}: {(x, y)}"
        struct.pack_into(">f", data, off, x - 16.0)
        save_hint_cnt += 1
    ui_patches.append({"group": "save_hints_shift_16", "count": save_hint_cnt, "range": "0x467a84..0x467c54"})

    # (D) All 9 JPN menu top-bar hints (0x44ffac..0x455274): shift top-bar X left by 16 or 10!
    menu_hdrs = [
        (0x44ffac, "main", 16, 0),
        (0x4507c0, "items", 10, 110),
        (0x451284, "status", 16, 110),
        (0x452050, "party", 16, 110),
        (0x4529a4, "settings", 16, 110),
        (0x453850, "shop", 16, 110),
        (0x45490c, "piano", 16, 110),
        (0x454e6c, "music", 10, 110),
        (0x455274, "photo_costume", 10, 110),
    ]
    kind_sizes = {3000: 2, 3100: 2, 707: 3, 700: 7, 100: 7, 130: 7, 200: 10}
    menu_shift_cnt = 0
    for start, grp, shift, min_x in menu_hdrs:
        assert struct.unpack_from(">7i", elf_bytes, start) == (130, 59, -370, -15, 1000, 1000, -1), grp
        p = start + 28
        c_grp = 0
        while True:
            kind, ident = struct.unpack_from(">2i", elf_bytes, p)
            if (kind == 3100 and ident == 0) or kind not in kind_sizes:
                break
            if kind in (100, 200, 700):
                x, y = struct.unpack_from(">2i", elf_bytes, p + 8)
                if min_x < x < 1000 and 0 <= y <= 47:
                    struct.pack_into(">i", data, p + 8, x - shift)
                    c_grp += 1
                    menu_shift_cnt += 1
            p += 4 * kind_sizes[kind]
        assert c_grp >= 4 and (c_grp % 2 == 0 or (grp == "photo_costume" and c_grp == 9)), f"Unexpected menu shift count {grp}: {c_grp}"
        ui_patches.append({"group": f"menu_{grp}", "shift": -shift, "items": c_grp})

    assert len(data) == len(elf_bytes), "ELF size changed!"
    summary = {
        "btx_patched_blobs": len(btx_reports),
        "char_names_12": char_log,
        "ext_items_inplace": ext_inplace,
        "ext_items_retargeted": ext_retargeted,
        "shops_patched": shop_patched,
        "ui_patches": ui_patches,
        "menu_top_bar_items_shifted": menu_shift_cnt,
        "elf_size": len(data),
    }
    return bytes(data), summary
