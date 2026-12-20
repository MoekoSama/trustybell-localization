"""Stage 1 PS3 Reprise (JP BLJS10023) inventory & EBOOT.BIN decryption:
1. Parse all 8 PS3 USRDIR/archives/*.files TOCs (read-only), compare file lists against Xbox 360 JP index.vmtoc.
2. Extract PS3 p1.fnt & p1_g.fnt from root.files into work/ps3_audit/.
3. Locate local rpcs3.exe / scetool toolchain and decrypt EBOOT.BIN -> work/ps3_audit/EBOOT.elf (strictly read-only on source!).
"""
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
from collections import Counter

PS3_ROOT = r"D:\Trusty Bell - Chopin no Yume Reprise (Japan)\Trusty Bell - Chopin no Yume Reprise (Japan)"
PS3_ARCHIVES = os.path.join(PS3_ROOT, "PS3_GAME", "USRDIR", "archives")
PS3_EBOOT = os.path.join(PS3_ROOT, "PS3_GAME", "USRDIR", "EBOOT.BIN")
JP360_TOC = r"d:\Trusty Bell - Chopin no Yume (Japan)\index.vmtoc"

OUT_DIR = r"e:\Gemini\trustybell_analysis\work\ps3_audit"


def read_ps3_files_toc(arc_path: str):
    with open(arc_path, "rb") as f:
        magic, total, count, _ = struct.unpack(">4sIII", f.read(16))
        assert magic == b"FILE", f"Not FILE archive: {arc_path}"
        fsize = os.fstat(f.fileno()).st_size
        entries = []
        for _ in range(count):
            raw_name, off, length = struct.unpack(">32sII8x", f.read(0x30))
            name = raw_name.split(b"\x00", 1)[0].decode("ascii").replace("\\", "/")
            assert off + length <= fsize
            entries.append({"archive": os.path.basename(arc_path), "path": name, "norm": name.lower(), "offset": off, "size": length})
    return fsize, entries


def read_360_vmtoc(toc_path: str):
    d = open(toc_path, "rb").read()
    out = {}
    for i in range(len(d) // 48):
        rec = d[i * 48:(i + 1) * 48]
        name = rec[:32].split(b"\x00", 1)[0].decode("ascii").replace("\\", "/").lower()
        dec_sz, flag = struct.unpack_from(">IB", rec, 32)
        out[name] = {"decoded_size": dec_sz, "flag": flag}
    return out


def main():
    os.makedirs(OUT_DIR, exist_ok=True)

    # 1. Inventory all 8 PS3 .files archives
    all_entries = []
    arc_summary = []
    ext_counts = Counter()
    for fn in sorted(os.listdir(PS3_ARCHIVES)):
        if not fn.endswith(".files"):
            continue
        p = os.path.join(PS3_ARCHIVES, fn)
        fsize, ents = read_ps3_files_toc(p)
        arc_summary.append({"archive": fn, "bytes": fsize, "count": len(ents)})
        all_entries.extend(ents)
        for e in ents:
            ext_counts[os.path.splitext(e["norm"])[1]] += 1

    ps3_map = {e["norm"]: e for e in all_entries}
    x360_map = read_360_vmtoc(JP360_TOC)

    ps3_e = sorted(k for k in ps3_map if k.endswith(".e"))
    x360_e = sorted(k for k in x360_map if k.endswith(".e"))
    shared_e = sorted(set(ps3_e) & set(x360_e))
    ps3_only_e = sorted(set(ps3_e) - set(x360_e))
    x360_only_e = sorted(set(x360_e) - set(ps3_e))

    ps3_bmd_bop_tex = sorted(k for k in ps3_map if os.path.splitext(k)[1] in (".bmd", ".bop", ".tex", ".fnt"))
    x360_bmd_bop_tex = sorted(k for k in x360_map if os.path.splitext(k)[1] in (".bmd", ".bop", ".tex", ".fnt"))

    print("=== PS3 ARCHIVES INVENTORY ===")
    for a in arc_summary:
        print(f"  {a['archive']:18s}: {a['count']:4d} entries | {a['bytes']/1e6:8.2f} MB")
    print(f"Total PS3 archive entries: {len(all_entries)} (unique paths: {len(ps3_map)})")
    print(f"Extensions: {dict(ext_counts.most_common())}")
    print(f".e files : PS3={len(ps3_e)}, 360={len(x360_e)}, shared={len(shared_e)}, PS3-only={len(ps3_only_e)}, 360-only={len(x360_only_e)}")
    print(f"  360-only .e ({len(x360_only_e)}): {x360_only_e}")
    print(f"  PS3-only .e ({len(ps3_only_e)}): {ps3_only_e[:35]}{' ...' if len(ps3_only_e)>35 else ''}")
    print(f"PS3-only .bmd/.bop/.tex/.fnt: {sorted(set(ps3_bmd_bop_tex) - set(x360_bmd_bop_tex))}")
    print(f"360-only .bmd/.bop/.tex/.fnt: {sorted(set(x360_bmd_bop_tex) - set(ps3_bmd_bop_tex))}")

    # 2. Extract PS3 p1.fnt and p1_g.fnt from root.files
    for fname in ("p1.fnt", "p1_g.fnt"):
        e = ps3_map[fname]
        src_arc = os.path.join(PS3_ARCHIVES, e["archive"])
        out_p = os.path.join(OUT_DIR, f"ps3_{fname}")
        with open(src_arc, "rb") as f:
            f.seek(e["offset"])
            data = f.read(e["size"])
        with open(out_p, "wb") as o:
            o.write(data)
        print(f"Extracted {out_p} ({len(data):,} B, SHA256={hashlib.sha256(data).hexdigest()[:16]}...)")

    # 3. Check RPCS3 & scetool availability and attempt EBOOT.BIN decryption!
    elf_out = os.path.join(OUT_DIR, "EBOOT.elf")
    rpcs3_path = None
    ref_py = r"E:\Gemini\so4-ps3-analysis\work\test_eboot_rpcs3.py"
    if os.path.isfile(ref_py):
        t = open(ref_py, encoding="utf-8").read()
        m = re.search(r'rpcs3\s*=\s*r"([^"]+)"', t)
        if m and os.path.isfile(m.group(1)):
            rpcs3_path = m.group(1)
    print(f"\nRPCS3 found: {rpcs3_path}")

    # Also check how so4-ps3-analysis signs/decrypts EBOOT
    so4_build = r"E:\Gemini\so4-ps3-analysis\full_patch\build_ps3_full_patch.py"
    if os.path.isfile(so4_build):
        t2 = open(so4_build, encoding="utf-8").read()
        for ln in t2.splitlines():
            if any(k in ln.lower() for k in ("scetool", "make_fself", "eboot", "decrypt", "rpcs3")):
                print("  [so4 ref]", ln.strip()[:120])

    # Decrypt EBOOT.BIN using a safe staged copy in OUT_DIR (never touch source!)
    decrypted_ok = False
    if rpcs3_path and not os.path.isfile(elf_out):
        staged_bin = os.path.join(OUT_DIR, "EBOOT_orig_copy.BIN")
        if not os.path.isfile(staged_bin):
            shutil.copy2(PS3_EBOOT, staged_bin)
        # Note: rpcs3 --decrypt <path> writes <path>.elf or decrypts in place/adjacent; check CLI
        print("Testing rpcs3 --help / decrypt...")
        res = subprocess.run([rpcs3_path, "--decrypt", staged_bin], capture_output=True, text=True, timeout=60, cwd=os.path.dirname(rpcs3_path))
        print(f"  rpcs3 --decrypt rc={res.returncode} stdout={res.stdout[:200]!r} stderr={res.stderr[:200]!r}")
        for cand in [staged_bin + ".elf", os.path.join(OUT_DIR, "EBOOT_orig_copy.elf"), os.path.join(OUT_DIR, "EBOOT.elf")]:
            if os.path.isfile(cand) and open(cand, "rb").read(4) == b"\x7fELF":
                if cand != elf_out:
                    os.replace(cand, elf_out)
                decrypted_ok = True
                break
        if not decrypted_ok and open(staged_bin, "rb").read(4) == b"\x7fELF":
            os.replace(staged_bin, elf_out)
            decrypted_ok = True
    elif os.path.isfile(elf_out) and open(elf_out, "rb").read(4) == b"\x7fELF":
        decrypted_ok = True

    if decrypted_ok:
        print(f"SUCCESS: Decrypted EBOOT.elf ready ({os.path.getsize(elf_out):,} B, magic=7F 45 4C 46)")
    else:
        print("NOTE: EBOOT.elf not yet decrypted via rpcs3 --decrypt (will check scetool / other decryptor next).")

    inv = {
        "ps3_root": PS3_ROOT,
        "eboot_size": os.path.getsize(PS3_EBOOT),
        "eboot_decrypted_elf": elf_out if decrypted_ok else None,
        "archives": arc_summary,
        "total_entries": len(all_entries),
        "ext_counts": dict(ext_counts),
        "e_stats": {"ps3": len(ps3_e), "x360": len(x360_e), "shared": len(shared_e), "ps3_only": len(ps3_only_e), "x360_only": len(x360_only_e)},
        "ps3_only_e": ps3_only_e,
        "x360_only_e": x360_only_e,
        "ps3_only_other": sorted(set(ps3_bmd_bop_tex) - set(x360_bmd_bop_tex)),
        "x360_only_other": sorted(set(x360_bmd_bop_tex) - set(ps3_bmd_bop_tex)),
        "entries": all_entries,
    }
    inv_path = os.path.join(OUT_DIR, "ps3_archives_inventory.json")
    with open(inv_path, "w", encoding="utf-8") as f:
        json.dump(inv, f, ensure_ascii=False, indent=2)
    print(f"Saved {inv_path}")


if __name__ == "__main__":
    main()
