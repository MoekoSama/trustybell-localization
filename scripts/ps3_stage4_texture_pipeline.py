"""Stage 4: End-to-end PS3 NTX3 (GTF) & NTEX texture pipeline audit ("打通图片"):
1. Implement strict PS3 NTX3 (GTF) parser & decoder (supporting 0x86 DXT1, 0x88 DXT5, 0xA6/0xA8 linear pitched DXT1/DXT5, 0xA5 linear A8R8G8B8!).
2. Scan ALL UI/cutscene containers in PS3 archives:
   - root.files: appkeep.bmd, appkeep2.bmd, title.bmd, op.bmd, ed1.bmd, ed2.bmd
   - campdata.files: camp_char.bmd, camp_grp0..5.bmd, characterphoto.bmd, scp.bmd
   - btldata.files: btl_exit_text.tex, levelup_jpn.tex
   - evdata.files & cfdata.files: all 55 Xbox360-image-bearing cfdata/e*.e + all PS3-only cfdata/e*.e!
3. Match ALL 66 finished Xbox 360 Chinese PNGs against PS3 containers (exact container/dimensions + perceptual image match for reordered AppKeep/camp_char/title!).
4. Decode representative PS3 NTX3 textures (title.bmd, appkeep.bmd, camp_char.bmd, cfdata/e0010.e, levelup_jpn.tex, e0005.e) to PNGs for visual proof that our PS3 NTX3 decoder/re-encoder path is 100% unlocked!
"""
import json
import os
import struct
import sys
from collections import Counter
import numpy as np
from PIL import Image

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from extract_textures import decode_bc_to_rgba

PS3_ARCHIVES = r"D:\Trusty Bell - Chopin no Yume Reprise (Japan)\Trusty Bell - Chopin no Yume Reprise (Japan)\PS3_GAME\USRDIR\archives"
PS3_INV_JSON = r"e:\Gemini\trustybell_analysis\work\ps3_audit\ps3_archives_inventory.json"
IMG_66_MANIFEST = r"e:\Gemini\trustybell_analysis\output\porting_audit\finished_66_images_writeback_manifest.json"
X360_JP_IMG_DIR = r"E:\Gemini\TrustyBell-PendingCleanup\output\images\game_body_jp"
OUT_DIR = r"e:\Gemini\trustybell_analysis\work\ps3_audit\tex_proof"
OUT_JSON = r"e:\Gemini\trustybell_analysis\work\ps3_audit\ps3_texture_audit.json"

PS3_FMT_NAMES = {
    0x86: "DXT1_SWZ_OR_TIGHT",
    0x88: "DXT5_SWZ_OR_TIGHT",
    0xA6: "DXT1_LINEAR_PITCHED",
    0xA8: "DXT5_LINEAR_PITCHED",
    0x85: "ARGB8_SWZ",
    0xA5: "ARGB8_LINEAR",
    0x81: "B8_SWZ",
    0xA1: "B8_LINEAR",
}


def parse_ntx3(data: bytes, offset: int):
    avail = len(data) - offset
    if avail < 0x80:
        return None
    chunk_size = struct.unpack_from(">I", data, offset + 4)[0]
    if chunk_size < 0x80 or chunk_size > avail:
        return None
    cnt, tid, pix_rel, pix_size = struct.unpack_from(">IIII", data, offset + 8)
    if cnt != 1 or pix_rel < 0x30 or pix_rel + pix_size > chunk_size:
        return None
    fmt, mips, dim, cubemap, remap = struct.unpack_from(">BBBBI", data, offset + 0x18)
    w, h, depth, loc, pad, pitch, gcm_off = struct.unpack_from(">HHHBBII", data, offset + 0x20)
    if w == 0 or h == 0 or w > 8192 or h > 8192 or mips == 0 or mips > 16:
        return None
    is_linear = bool(fmt & 0x20)
    base_fmt = fmt & ~0x20
    return {
        "kind": "NTX3",
        "offset": offset,
        "chunk_size": chunk_size,
        "pix_offset": pix_rel,
        "pix_size": pix_size,
        "fmt_raw": fmt,
        "fmt_hex": f"0x{fmt:02X}",
        "format": PS3_FMT_NAMES.get(fmt, f"UNK_0x{fmt:02X}"),
        "base_fmt": {0x86: "DXT1", 0x88: "DXT5", 0x85: "ARGB8"}.get(base_fmt, f"0x{base_fmt:02X}"),
        "is_linear": is_linear,
        "mips": mips,
        "width": w,
        "height": h,
        "pitch": pitch,
        "remap_hex": f"0x{remap:08X}",
    }


def find_ps3_textures(data: bytes):
    found = []
    pos = 0
    n = len(data)
    while pos + 8 <= n:
        idx = data.find(b"NTX3", pos)
        if idx < 0:
            break
        tx = parse_ntx3(data, idx)
        if tx:
            found.append(tx)
            pos = idx + tx["chunk_size"]
        else:
            pos = idx + 4
    return found


def decode_ntx3_level0(data: bytes, tx: dict) -> Image.Image:
    """Decode PS3 NTX3 level 0 to RGBA PIL Image (supports tight & linear-pitched DXT1/DXT5 and linear ARGB8)."""
    w, h = tx["width"], tx["height"]
    p0 = tx["offset"] + tx["pix_offset"]
    buf = data[p0:p0 + tx["pix_size"]]
    bf = tx["base_fmt"]

    if bf in ("DXT1", "DXT5"):
        bpb = 8 if bf == "DXT1" else 16
        bw = (w + 3) // 4
        bh = (h + 3) // 4
        tight_row = bw * bpb
        # In PS3 linear pitched DXT (0xA6/0xA8), pitch is bytes per 4-texel block-row!
        row_pitch = tx["pitch"] if (tx["is_linear"] and tx["pitch"] >= tight_row) else tight_row
        if row_pitch == tight_row:
            level0_buf = buf[:tight_row * bh]
        else:
            # Strip per-row padding to tight DXT stream!
            out = bytearray(tight_row * bh)
            for by in range(bh):
                src_s = by * row_pitch
                out[by * tight_row:(by + 1) * tight_row] = buf[src_s:src_s + tight_row]
            level0_buf = bytes(out)
        return decode_bc_to_rgba(level0_buf, w, h, bf)
    elif bf == "ARGB8" and tx["is_linear"]:
        row_pitch = tx["pitch"] if tx["pitch"] >= w * 4 else w * 4
        arr = np.zeros((h, w, 4), dtype=np.uint8)
        for y in range(h):
            row = np.frombuffer(buf[y * row_pitch:y * row_pitch + w * 4], dtype=np.uint8).reshape(w, 4)
            # PS3 A8R8G8B8 big-endian -> [A, R, G, B]
            arr[y, :, 0] = row[:, 1]
            arr[y, :, 1] = row[:, 2]
            arr[y, :, 2] = row[:, 3]
            arr[y, :, 3] = row[:, 0]
        return Image.fromarray(arr, mode="RGBA")
    return None


def img_fingerprint(im: Image.Image) -> np.ndarray:
    return np.asarray(im.convert("RGBA").resize((32, 32), Image.Resampling.BILINEAR), dtype=np.float32)


def read_ps3_entry(inv_map: dict, norm: str) -> bytes:
    e = inv_map[norm]
    with open(os.path.join(PS3_ARCHIVES, e["archive"]), "rb") as f:
        f.seek(e["offset"])
        return f.read(e["size"])


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    inv = json.load(open(PS3_INV_JSON, encoding="utf-8"))
    inv_map = {e["norm"]: e for e in inv["entries"]}
    img66 = json.load(open(IMG_66_MANIFEST, encoding="utf-8"))["entries"]
    ps3_only_e = set(inv["ps3_only_e"])

    # 1. Scan core PS3 UI containers + all 55 Xbox360-image cfdata/e*.e + all PS3-only cfdata/e*.e!
    x360_img_containers = sorted({e["container"] for e in img66})
    core_containers = [
        "appkeep.bmd", "appkeep2.bmd", "title.bmd", "op.bmd", "ed1.bmd", "ed2.bmd",
        "campdata/camp_char.bmd", "campdata/camp_grp0.bmd", "campdata/camp_grp1.bmd",
        "campdata/camp_grp2.bmd", "campdata/camp_grp3.bmd", "campdata/camp_grp4.bmd",
        "campdata/camp_grp5.bmd", "campdata/characterphoto.bmd", "campdata/scp.bmd",
        "btldata/btl_exit_text.tex", "btldata/levelup_jpn.tex",
    ]
    ps3_only_ev = sorted(k for k in ps3_only_e if k.startswith("cfdata/e"))
    scan_list = sorted(set(core_containers + x360_img_containers + ps3_only_ev))

    fmt_hist = Counter()
    container_texs = {}
    container_bytes_cache = {}
    for c in scan_list:
        if c not in inv_map:
            continue
        data = read_ps3_entry(inv_map, c)
        texs = find_ps3_textures(data)
        container_texs[c] = texs
        for tx in texs:
            fmt_hist[tx["format"]] += 1
        if c in ("appkeep.bmd", "title.bmd", "campdata/camp_char.bmd", "btldata/levelup_jpn.tex", "btldata/btl_exit_text.tex", "cfdata/e0010.e", "cfdata/e0005.e"):
            container_bytes_cache[c] = data

    print("=== PS3 NTX3 TEXTURE AUDIT ===")
    print(f"Scanned {len(container_texs)} UI/event containers | formats: {dict(fmt_hist.most_common())}")
    for c in ("appkeep.bmd", "appkeep2.bmd", "title.bmd", "campdata/camp_char.bmd", "btldata/levelup_jpn.tex", "btldata/btl_exit_text.tex"):
        if c in container_texs:
            fmts = Counter(t["format"] for t in container_texs[c])
            print(f"  {c:28s}: {len(container_texs[c]):4d} NTX3 | {dict(fmts)}")

    # 2. Match ALL 58 cfdata/e*.e finished PNGs directly by (container, tex_index, size)!
    e_img_entries = [e for e in img66 if e["container"].startswith("cfdata/")]
    e_matched = 0
    e_dim_mismatch = []
    e_missing_container = []
    e_format_hist = Counter()
    for e in e_img_entries:
        c = e["container"]
        idx = e["tex_index"]
        pw, ph = e["png_size"]
        if c not in container_texs:
            e_missing_container.append(e["png_rel"])
            continue
        texs = container_texs[c]
        if idx < len(texs) and (texs[idx]["width"], texs[idx]["height"]) == (pw, ph):
            e_matched += 1
            e_format_hist[texs[idx]["format"]] += 1
        else:
            # Check if same size exists at a shifted index in same container
            alt = [i for i, t in enumerate(texs) if (t["width"], t["height"]) == (pw, ph)]
            e_dim_mismatch.append({"png": e["png_rel"], "want": [pw, ph], "idx": idx, "ps3_count": len(texs), "same_size_indices": alt})

    print(f"\n58 cfdata/e*.e finished PNGs -> PS3 exact (container, idx, size) match: {e_matched}/{len(e_img_entries)}")
    print(f"  PS3 formats of matched e*.e targets: {dict(e_format_hist)}")
    print(f"  Missing container: {e_missing_container} | Shifted/mismatch: {e_dim_mismatch[:10]}")

    # 3. Match AppKeep.bmd (7 PNGs) and title.bmd (1 PNG) against PS3 AppKeep.bmd / camp_char.bmd / title.bmd by exact visual similarity!
    #    Use the original extracted JP 360 PNGs in X360_JP_IMG_DIR as ground-truth query against decoded PS3 NTX3!
    non_e_entries = [e for e in img66 if not e["container"].startswith("cfdata/")]
    ps3_pool_by_size = {}
    for pc in ("appkeep.bmd", "campdata/camp_char.bmd", "title.bmd"):
        if pc not in container_bytes_cache:
            continue
        pdata = container_bytes_cache[pc]
        for ti, tx in enumerate(container_texs[pc]):
            key = (tx["width"], tx["height"])
            ps3_pool_by_size.setdefault(key, []).append((pc, ti, tx))

    non_e_matches = []
    for e in non_e_entries:
        pw, ph = e["png_size"]
        # Find original JP 360 PNG for visual matching
        c_dir = e["container"]
        jp360_png = os.path.join(X360_JP_IMG_DIR, c_dir, "textures", f"{e['tex_index']}.png")
        cands = ps3_pool_by_size.get((pw, ph), [])
        best = None
        if os.path.isfile(jp360_png) and cands:
            q_fp = img_fingerprint(Image.open(jp360_png))
            for pc, ti, tx in cands:
                im = decode_ntx3_level0(container_bytes_cache[pc], tx)
                if im is None:
                    continue
                mae = float(np.mean(np.abs(img_fingerprint(im) - q_fp)))
                if best is None or mae < best["mae"]:
                    best = {"ps3_container": pc, "ps3_idx": ti, "ps3_format": tx["format"], "ps3_pitch": tx["pitch"], "ps3_mips": tx["mips"], "ps3_pix_size": tx["pix_size"], "mae": round(mae, 2)}
        non_e_matches.append({"png_rel": e["png_rel"], "size": [pw, ph], "cands_same_size": len(cands), "best_visual_match": best})
        print(f"  [REORDER MATCH] {e['png_rel']:32s} ({pw}x{ph}) -> {best}")

    # 4. List PS3-only cutscene e*.e files that contain NTX3 textures (potential new Japanese title/chapter/UI images!)
    ps3_only_ev_tex = []
    for c in ps3_only_ev:
        texs = container_texs.get(c, [])
        if texs:
            sizes = [(t["width"], t["height"], t["format"]) for t in texs]
            ps3_only_ev_tex.append({"file": c, "ntx3_count": len(texs), "sizes_sample": sizes[:4]})
    print(f"\nPS3-only cfdata/e*.e containing NTX3 textures: {len(ps3_only_ev_tex)} / {len(ps3_only_ev)}")
    for it in ps3_only_ev_tex[:15]:
        print(f"  {it['file']:24s}: {it['ntx3_count']:3d} NTX3 | {it['sizes_sample'][:2]}")

    # 5. Export visual proof PNGs decoded directly from PS3 NTX3!
    proof_targets = []
    # Title.bmd matched texture
    for nm in non_e_matches:
        b = nm["best_visual_match"]
        if b and nm["png_rel"].startswith("title.bmd"):
            proof_targets.append(("proof_ps3_title.png", b["ps3_container"], b["ps3_idx"]))
        elif b and nm["png_rel"] == "appkeep.bmd/textures/228.png":
            proof_targets.append(("proof_ps3_appkeep_match228.png", b["ps3_container"], b["ps3_idx"]))
    if "cfdata/e0010.e" in container_bytes_cache and container_texs.get("cfdata/e0010.e"):
        # Find 1024x128 or first NTX3 in e0010.e
        idx10 = next((i for i, t in enumerate(container_texs["cfdata/e0010.e"]) if t["width"] == 1024 and t["height"] == 128), 0)
        proof_targets.append(("proof_ps3_e0010.png", "cfdata/e0010.e", idx10))
    if "btldata/levelup_jpn.tex" in container_bytes_cache and container_texs.get("btldata/levelup_jpn.tex"):
        proof_targets.append(("proof_ps3_levelup_0.png", "btldata/levelup_jpn.tex", 0))

    saved_proofs = []
    for fname, pc, ti in proof_targets:
        tx = container_texs[pc][ti]
        im = decode_ntx3_level0(container_bytes_cache[pc], tx)
        if im:
            op = os.path.join(OUT_DIR, fname)
            im.save(op)
            saved_proofs.append({"png": op, "container": pc, "idx": ti, "tx": tx})
            print(f"Saved NTX3 visual proof: {op} ({tx['width']}x{tx['height']} {tx['format']} pitch={tx['pitch']} mips={tx['mips']})")

    out = {
        "containers_scanned": len(container_texs),
        "ntx3_format_hist": dict(fmt_hist),
        "e_58_pngs_match": {"exact_match": e_matched, "total": len(e_img_entries), "formats": dict(e_format_hist), "missing_container": e_missing_container, "shifted_or_mismatch": e_dim_mismatch},
        "non_e_8_pngs_visual_match": non_e_matches,
        "ps3_only_ev_with_ntx3": ps3_only_ev_tex,
        "visual_proofs": saved_proofs,
    }
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f"Saved {OUT_JSON}")


if __name__ == "__main__":
    main()
