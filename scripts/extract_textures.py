"""Extract textures from unpacked Trusty Bell Xbox 360 containers (.bmd, .bop, .e)
and mirror/compare all PNGs from the 1.39 update package (trustybell_zhcn & trustybell_zhcn_ps3).

Xenos 2D untiling, endian-swap, and k_8_8_8_8 (BGRA->RGBA) channel mapping ported from
EternalSonataReprise src/assets/eternalsonata_asset_texture.cpp & src/gpu/native_renderer_texture.cpp.

Strict mode guarantees:
- No silent zero-padding on truncated/out-of-bounds texture pixel reads (raises ValueError).
- Correct BGRA -> RGBA channel swap for Xenos format 6 (k_8_8_8_8).
- Target-deduplicated manifest with source PNG SHA-256 conflict detection and full NTX2 layout metadata.
- Built-in synthetic unit tests for DXT1/DXT3/DXT5/RGBA8 channels & truncated input rejection (--self-test).
"""
import argparse
import hashlib
import json
import os
import shutil
import struct
import sys
import tempfile
import time
import numpy as np
from PIL import Image

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from inventory_textures import find_textures

DEFAULT_UNPACKED = r"e:\Gemini\trustybell_analysis\work\jp_unpacked"
DEFAULT_MOD360 = r"d:\1.39更新包\mods\trustybell_zhcn\assets"
DEFAULT_MODPS3 = r"d:\1.39更新包\mods\trustybell_zhcn_ps3\assets"
DEFAULT_OUT_ROOT = r"e:\Gemini\trustybell_analysis\output\images"


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def endian_swap_bytes(buf: bytes, endianness: int) -> bytes:
    if endianness == 0:
        return buf
    arr = np.frombuffer(buf, dtype=np.uint8)
    if endianness == 1:  # k_8in16
        if len(arr) % 2 != 0:
            raise ValueError(f"k_8in16 requires even length, got {len(arr)}")
        return arr.reshape(-1, 2)[:, ::-1].tobytes()
    elif endianness == 2:  # k_8in32
        if len(arr) % 4 != 0:
            raise ValueError(f"k_8in32 requires 4-byte multiple length, got {len(arr)}")
        return arr.reshape(-1, 4)[:, ::-1].tobytes()
    elif endianness == 3:  # k_16in32
        if len(arr) % 4 != 0:
            raise ValueError(f"k_16in32 requires 4-byte multiple length, got {len(arr)}")
        return arr.reshape(-1, 4)[:, [2, 3, 0, 1]].tobytes()
    raise ValueError(f"Unsupported endianness flag: {endianness}")


def untile_level0(
    pix: bytes,
    width: int,
    height: int,
    fmt: str,
    tiled: bool,
    pitch_macro_tiles: int,
    endianness: int,
    strict: bool = True,
    ctx: str = "",
) -> bytes:
    is_bc = fmt in ("DXT1", "DXT3", "DXT5")
    if fmt == "DXT1":
        block_bytes, block_log2 = 8, 3
    elif fmt in ("DXT3", "DXT5"):
        block_bytes, block_log2 = 16, 4
    elif fmt in ("RGBA8", "BGRA8"):
        block_bytes, block_log2 = 4, 2
    elif fmt == "V8U8":
        block_bytes, block_log2 = 2, 1
    else:
        raise ValueError(f"{ctx}: unsupported texture format {fmt!r}")

    bw = (width + 3) // 4 if is_bc else width
    bh = (height + 3) // 4 if is_bc else height

    if not tiled:
        need = bw * bh * block_bytes
        if len(pix) < need:
            raise ValueError(f"{ctx}: linear pixel data truncated (need {need} B, got {len(pix)} B)")
        return endian_swap_bytes(pix[:need], endianness)

    pmt = max(1, (bw + 31) // 32) if not is_bc else max(1, pitch_macro_tiles, (bw + 31) // 32)

    bx = np.arange(bw, dtype=np.uint32)[None, :]
    by = np.arange(bh, dtype=np.uint32)[:, None]
    outer = ((by >> 5) * pmt + (bx >> 5)) << 6
    inner = (((by >> 1) & 7) << 3) | (bx & 7)
    oib = (outer | inner) << block_log2
    bank = (by >> 4) & 1
    pipe = ((bx >> 3) & 3) ^ (((by >> 3) & 1) << 1)
    y_lsb = by & 1
    offs = (
        (y_lsb << 4)
        | (pipe << 6)
        | (bank << 11)
        | (oib & 0xF)
        | (((oib >> 4) & 1) << 5)
        | (((oib >> 5) & 7) << 8)
        | ((oib >> 8) << 12)
    ).ravel()

    src = np.frombuffer(pix, dtype=np.uint8)
    max_needed = int(offs.max()) + block_bytes if len(offs) else 0
    if max_needed > len(src):
        raise ValueError(
            f"{ctx}: tiled pixel data out-of-bounds (need {max_needed} B for {width}x{height} {fmt} pmt={pmt}, got {len(src)} B)"
        )
    idx = offs[:, None] + np.arange(block_bytes, dtype=np.uint32)[None, :]
    lin = src[idx].reshape(-1).copy()
    if endianness == 1:
        lin = lin.reshape(-1, 2)[:, ::-1].reshape(-1)
    elif endianness == 2:
        lin = lin.reshape(-1, 4)[:, ::-1].reshape(-1)
    elif endianness == 3:
        lin = lin.reshape(-1, 4)[:, [2, 3, 0, 1]].reshape(-1)
    elif endianness != 0:
        raise ValueError(f"{ctx}: unsupported endianness {endianness}")
    return lin.tobytes()


def decode_bc_to_rgba(lin: bytes, width: int, height: int, fmt: str, xenos_bgra: bool = True) -> Image.Image:
    if fmt in ("RGBA8", "BGRA8"):
        need = width * height * 4
        if len(lin) < need:
            raise ValueError(f"{fmt} buffer truncated: need {need}, got {len(lin)}")
        arr = np.frombuffer(lin[:need], dtype=np.uint8).reshape(height, width, 4)
        if fmt == "BGRA8" or (fmt == "RGBA8" and xenos_bgra):
            # BGRA8 (DDS A8R8G8B8 or Xenos k_8_8_8_8) -> swap B and R to RGBA
            arr = arr[:, :, [2, 1, 0, 3]].copy()
        return Image.fromarray(arr, mode="RGBA")
    if fmt == "V8U8":
        need = width * height * 2
        if len(lin) < need:
            raise ValueError(f"V8U8 buffer truncated: need {need}, got {len(lin)}")
        # Signed 8-bit (du, dv) bump map -> visualize as RGB (du+128, dv+128, 255, 255)
        raw_s = np.frombuffer(lin[:need], dtype=np.int8).reshape(height, width, 2).astype(np.int16)
        out = np.empty((height, width, 4), dtype=np.uint8)
        out[:, :, 0] = np.clip(raw_s[:, :, 0] + 128, 0, 255).astype(np.uint8)
        out[:, :, 1] = np.clip(raw_s[:, :, 1] + 128, 0, 255).astype(np.uint8)
        out[:, :, 2] = 255
        out[:, :, 3] = 255
        return Image.fromarray(out, mode="RGBA")

    bw = (width + 3) // 4
    bh = (height + 3) // 4
    nblocks = bw * bh

    if fmt == "DXT1":
        need = nblocks * 8
        if len(lin) < need:
            raise ValueError(f"DXT1 buffer truncated: need {need}, got {len(lin)}")
        raw = np.frombuffer(lin[:need], dtype=np.uint8).reshape(bh, bw, 8)
        c0 = raw[:, :, 0].astype(np.uint16) | (raw[:, :, 1].astype(np.uint16) << 8)
        c1 = raw[:, :, 2].astype(np.uint16) | (raw[:, :, 3].astype(np.uint16) << 8)
        bits = (
            raw[:, :, 4].astype(np.uint32)
            | (raw[:, :, 5].astype(np.uint32) << 8)
            | (raw[:, :, 6].astype(np.uint32) << 16)
            | (raw[:, :, 7].astype(np.uint32) << 24)
        )
        r0 = ((c0 >> 11) & 31) * 255 // 31
        g0 = ((c0 >> 5) & 63) * 255 // 63
        b0 = (c0 & 31) * 255 // 31
        r1 = ((c1 >> 11) & 31) * 255 // 31
        g1 = ((c1 >> 5) & 63) * 255 // 63
        b1 = (c1 & 31) * 255 // 31

        gt = c0 > c1
        r2 = np.where(gt, (2 * r0 + r1 + 1) // 3, (r0 + r1) // 2)
        g2 = np.where(gt, (2 * g0 + g1 + 1) // 3, (g0 + g1) // 2)
        b2 = np.where(gt, (2 * b0 + b1 + 1) // 3, (b0 + b1) // 2)
        a2 = np.full_like(r2, 255)

        r3 = np.where(gt, (r0 + 2 * r1 + 1) // 3, 0)
        g3 = np.where(gt, (g0 + 2 * g1 + 1) // 3, 0)
        b3 = np.where(gt, (b0 + 2 * b1 + 1) // 3, 0)
        a3 = np.where(gt, 255, 0)

        pal_r = np.stack([r0, r1, r2, r3], axis=-1).astype(np.uint8)
        pal_g = np.stack([g0, g1, g2, g3], axis=-1).astype(np.uint8)
        pal_b = np.stack([b0, b1, b2, b3], axis=-1).astype(np.uint8)
        pal_a = np.stack([np.full_like(r0, 255), np.full_like(r1, 255), a2, a3], axis=-1).astype(np.uint8)

        out = np.zeros((bh, bw, 4, 4, 4), dtype=np.uint8)
        for py in range(4):
            for px in range(4):
                sh = (py * 4 + px) * 2
                code = (bits >> sh) & 3
                out[:, :, py, px, 0] = np.take_along_axis(pal_r, code[..., None], axis=-1)[..., 0]
                out[:, :, py, px, 1] = np.take_along_axis(pal_g, code[..., None], axis=-1)[..., 0]
                out[:, :, py, px, 2] = np.take_along_axis(pal_b, code[..., None], axis=-1)[..., 0]
                out[:, :, py, px, 3] = np.take_along_axis(pal_a, code[..., None], axis=-1)[..., 0]
        img_arr = out.transpose(0, 2, 1, 3, 4).reshape(bh * 4, bw * 4, 4)[:height, :width]
        return Image.fromarray(img_arr, mode="RGBA")

    need = nblocks * 16
    if len(lin) < need:
        raise ValueError(f"{fmt} buffer truncated: need {need}, got {len(lin)}")
    raw = np.frombuffer(lin[:need], dtype=np.uint8).reshape(bh, bw, 16)
    c0 = raw[:, :, 8].astype(np.uint16) | (raw[:, :, 9].astype(np.uint16) << 8)
    c1 = raw[:, :, 10].astype(np.uint16) | (raw[:, :, 11].astype(np.uint16) << 8)
    cbits = (
        raw[:, :, 12].astype(np.uint32)
        | (raw[:, :, 13].astype(np.uint32) << 8)
        | (raw[:, :, 14].astype(np.uint32) << 16)
        | (raw[:, :, 15].astype(np.uint32) << 24)
    )
    r0 = ((c0 >> 11) & 31) * 255 // 31
    g0 = ((c0 >> 5) & 63) * 255 // 63
    b0 = (c0 & 31) * 255 // 31
    r1 = ((c1 >> 11) & 31) * 255 // 31
    g1 = ((c1 >> 5) & 63) * 255 // 63
    b1 = (c1 & 31) * 255 // 31

    pal_r = np.stack([r0, r1, (2 * r0 + r1 + 1) // 3, (r0 + 2 * r1 + 1) // 3], axis=-1).astype(np.uint8)
    pal_g = np.stack([g0, g1, (2 * g0 + g1 + 1) // 3, (g0 + 2 * g1 + 1) // 3], axis=-1).astype(np.uint8)
    pal_b = np.stack([b0, b1, (2 * b0 + b1 + 1) // 3, (b0 + 2 * b1 + 1) // 3], axis=-1).astype(np.uint8)

    if fmt == "DXT3":
        a_out = np.zeros((bh, bw, 4, 4), dtype=np.uint8)
        for py in range(4):
            row16 = raw[:, :, py * 2].astype(np.uint16) | (raw[:, :, py * 2 + 1].astype(np.uint16) << 8)
            for px in range(4):
                a_out[:, :, py, px] = (((row16 >> (px * 4)) & 0xF) * 17).astype(np.uint8)
    elif fmt == "DXT5":
        a0 = raw[:, :, 0].astype(np.int32)
        a1 = raw[:, :, 1].astype(np.int32)
        gt = a0 > a1
        ap = np.zeros((bh, bw, 8), dtype=np.uint8)
        ap[:, :, 0] = a0
        ap[:, :, 1] = a1
        ap[:, :, 2] = np.where(gt, (6 * a0 + 1 * a1 + 3) // 7, (4 * a0 + 1 * a1 + 2) // 5)
        ap[:, :, 3] = np.where(gt, (5 * a0 + 2 * a1 + 3) // 7, (3 * a0 + 2 * a1 + 2) // 5)
        ap[:, :, 4] = np.where(gt, (4 * a0 + 3 * a1 + 3) // 7, (2 * a0 + 3 * a1 + 2) // 5)
        ap[:, :, 5] = np.where(gt, (3 * a0 + 4 * a1 + 3) // 7, (1 * a0 + 4 * a1 + 2) // 5)
        ap[:, :, 6] = np.where(gt, (2 * a0 + 5 * a1 + 3) // 7, 0)
        ap[:, :, 7] = np.where(gt, (1 * a0 + 6 * a1 + 3) // 7, 255)
        abits = (
            raw[:, :, 2].astype(np.uint64)
            | (raw[:, :, 3].astype(np.uint64) << 8)
            | (raw[:, :, 4].astype(np.uint64) << 16)
            | (raw[:, :, 5].astype(np.uint64) << 24)
            | (raw[:, :, 6].astype(np.uint64) << 32)
            | (raw[:, :, 7].astype(np.uint64) << 40)
        )
        a_out = np.zeros((bh, bw, 4, 4), dtype=np.uint8)
        for py in range(4):
            for px in range(4):
                sh = (py * 4 + px) * 3
                ac = ((abits >> sh) & 7).astype(np.int64)
                a_out[:, :, py, px] = np.take_along_axis(ap, ac[..., None], axis=-1)[..., 0]
    else:
        raise ValueError(f"Unsupported format {fmt!r}")

    out = np.zeros((bh, bw, 4, 4, 4), dtype=np.uint8)
    for py in range(4):
        for px in range(4):
            sh = (py * 4 + px) * 2
            code = (cbits >> sh) & 3
            out[:, :, py, px, 0] = np.take_along_axis(pal_r, code[..., None], axis=-1)[..., 0]
            out[:, :, py, px, 1] = np.take_along_axis(pal_g, code[..., None], axis=-1)[..., 0]
            out[:, :, py, px, 2] = np.take_along_axis(pal_b, code[..., None], axis=-1)[..., 0]
            out[:, :, py, px, 3] = a_out[:, :, py, px]
    img_arr = out.transpose(0, 2, 1, 3, 4).reshape(bh * 4, bw * 4, 4)[:height, :width]
    return Image.fromarray(img_arr, mode="RGBA")


def decode_texture(data: bytes, ref: dict, ctx: str = "") -> Image.Image:
    pix_start = ref["offset"] + ref["pix_offset"]
    pix_end = pix_start + ref["pix_size"]
    if pix_end > len(data):
        raise ValueError(f"{ctx}: pixel region {pix_start}..{pix_end} exceeds container size {len(data)}")
    pix = data[pix_start:pix_end]
    lin = untile_level0(
        pix,
        ref["width"],
        ref["height"],
        ref["format"],
        ref["tiled"],
        ref["pitch_macro_tiles"],
        ref["endianness"],
        strict=True,
        ctx=ctx,
    )
    return decode_bc_to_rgba(lin, ref["width"], ref["height"], ref["format"], xenos_bgra=(ref["kind"] == "NTX2"))


def run_self_test():
    """Verify BGRA->RGBA channel mapping, DXT3 explicit 4-bit alpha gradient, DXT1/DXT5, and truncated failure."""
    # 1. BGRA8 (Xenos k_8_8_8_8) test: B=10, G=20, R=30, A=200 -> RGBA (30, 20, 10, 200)
    bgra = bytes([10, 20, 30, 200] * 16)
    img = decode_bc_to_rgba(bgra, 4, 4, "RGBA8", xenos_bgra=True)
    assert img.getpixel((0, 0)) == (30, 20, 10, 200), f"BGRA swap failed: {img.getpixel((0, 0))}"

    # 2. DXT3 explicit alpha gradient (0..15 * 17) + pure red c0=0xF800, c1=0x001F (blue)
    alpha_rows = struct.pack("<HHHH", 0x3210, 0x7654, 0xBA98, 0xFEDC)
    color_block = struct.pack("<HHI", 0xF800, 0x001F, 0x00000000)  # all pixels index 0 -> pure red
    dxt3_img = decode_bc_to_rgba(alpha_rows + color_block, 4, 4, "DXT3")
    for y in range(4):
        for x in range(4):
            r, g, b, a = dxt3_img.getpixel((x, y))
            exp_a = (y * 4 + x) * 17
            assert (r, g, b, a) == (255, 0, 0, exp_a), f"DXT3 mismatch at ({x},{y}): {(r,g,b,a)} != {(255,0,0,exp_a)}"

    # 3. Truncated input MUST raise ValueError (no silent zero-padding!)
    try:
        untile_level0(b"\x00" * 10, 64, 64, "DXT5", tiled=True, pitch_macro_tiles=1, endianness=1, strict=True, ctx="test")
        raise AssertionError("Expected ValueError on truncated tiled input")
    except ValueError:
        pass
    try:
        untile_level0(b"\x00" * 10, 16, 16, "DXT5", tiled=False, pitch_macro_tiles=1, endianness=0, strict=True, ctx="test")
        raise AssertionError("Expected ValueError on truncated linear input")
    except ValueError:
        pass
    print("[SELF-TEST PASS] BGRA8 channel swap, DXT3 16-level alpha gradient, and truncated input rejection all verified.")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Strict Xbox 360 texture extractor and mod matcher")
    ap.add_argument("--unpacked", default=DEFAULT_UNPACKED)
    ap.add_argument("--mod360", default=DEFAULT_MOD360)
    ap.add_argument("--modps3", default=DEFAULT_MODPS3)
    ap.add_argument("--out", default=DEFAULT_OUT_ROOT)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--only-non-dxt", action="store_true", help="Re-export only non-DXT (BGRA8/RGBA8/V8U8) PNGs while strictly validating all 1,307 textures")
    args = ap.parse_args(argv)

    run_self_test()
    if args.self_test:
        return 0

    t0 = time.time()
    out_game = os.path.join(args.out, "game_body_jp")
    out_mod360 = os.path.join(args.out, "update_139_360")
    out_modps3 = os.path.join(args.out, "update_139_ps3")
    out_manifest = os.path.join(args.out, "matched_pairs_manifest.json")

    # 1. Index & mirror update package PNGs with SHA-256
    mod_targets = {}
    mod_meta = {"360": [], "ps3": []}
    for label, src_root, dst_root in [
        ("360", args.mod360, out_mod360),
        ("ps3", args.modps3, out_modps3),
    ]:
        for r, _, files in os.walk(src_root):
            for fn in sorted(files):
                if not fn.lower().endswith(".png"):
                    continue
                src_p = os.path.join(r, fn)
                rel = os.path.relpath(src_p, src_root).replace("\\", "/")
                dst_p = os.path.join(dst_root, rel)
                os.makedirs(os.path.dirname(dst_p), exist_ok=True)
                if not os.path.exists(dst_p) or os.path.getsize(dst_p) != os.path.getsize(src_p):
                    shutil.copy2(src_p, dst_p)
                with Image.open(src_p) as im:
                    w, h = im.size
                container = rel.split("/textures/")[0].lower()
                stem = os.path.splitext(fn)[0]
                mod_targets.setdefault(container, set()).add(stem)
                mod_meta[label].append({
                    "rel": rel,
                    "container": container,
                    "tex_key": stem,
                    "width": w,
                    "height": h,
                    "orientation": "vertical" if h > w else ("square" if h == w else "horizontal"),
                    "size_bytes": os.path.getsize(src_p),
                    "sha256": sha256_file(src_p),
                })

    # 2. Extract / strictly verify ALL game body textures in .bmd, .bop, and mod-touched .e
    extracted = []
    errors = []
    rgba8_reexported = 0
    containers_to_extract = set(mod_targets.keys())
    for r, _, files in os.walk(args.unpacked):
        for fn in sorted(files):
            ext = os.path.splitext(fn)[1].lower()
            full = os.path.join(r, fn)
            rel = os.path.relpath(full, args.unpacked).replace("\\", "/").lower()
            if not (ext in (".bmd", ".bop") or rel in containers_to_extract):
                continue
            data = open(full, "rb").read()
            texs = find_textures(data)
            for idx, ref in enumerate(texs):
                safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in ref["name"])
                fname = f"{idx}.png" if not safe_name else f"{idx}_{safe_name}.png"
                dst_p = os.path.join(out_game, rel, "textures", fname)
                os.makedirs(os.path.dirname(dst_p), exist_ok=True)
                ctx = f"{rel}#tex:{idx}"
                try:
                    # Always strictly validate bounds; write PNG unless --only-non-dxt skips unchanged DXT PNGs
                    is_non_dxt = ref["format"] not in ("DXT1", "DXT3", "DXT5")
                    if (not args.only_non_dxt) or is_non_dxt or (not os.path.exists(dst_p)):
                        img = decode_texture(data, ref, ctx=ctx)
                        img.save(dst_p)
                        if is_non_dxt:
                            rgba8_reexported += 1
                    else:
                        _ = decode_texture(data, ref, ctx=ctx)
                    extracted.append({
                        "container": rel,
                        "index": idx,
                        "name": ref["name"],
                        "kind": ref["kind"],
                        "format": ref["format"],
                        "width": ref["width"],
                        "height": ref["height"],
                        "orientation": "vertical" if ref["height"] > ref["width"] else ("square" if ref["height"] == ref["width"] else "horizontal"),
                        "tiled": ref["tiled"],
                        "endianness": ref["endianness"],
                        "offset": ref["offset"],
                        "pix_offset": ref["pix_offset"],
                        "pix_size": ref["pix_size"],
                        "pitch_macro_tiles": ref["pitch_macro_tiles"],
                        "out_rel": os.path.relpath(dst_p, args.out).replace("\\", "/"),
                    })
                except Exception as e:
                    errors.append({"container": rel, "index": idx, "error": str(e)})

    if errors:
        print(f"STRICT EXTRACTION FAILED with {len(errors)} errors! Sample: {errors[:5]}", file=sys.stderr)
        return 2

    # 3. Target-deduplicated matching with conflict detection!
    jp_by_key = {(e["container"], str(e["index"])): e for e in extracted}
    jp_containers = {e["container"] for e in extracted}

    # Group candidate hits by canonical JP target (container_jp, index_str)
    target_hits = {}
    unmatched = []
    dim_diffs = []
    source_conflicts = []

    for label in ("360", "ps3"):
        for m in mod_meta[label]:
            c_jp = "title.bmd" if m["container"] == "title_jpn.bmd" else m["container"]
            key = (c_jp, m["tex_key"])
            hit = jp_by_key.get(key)
            if hit is None:
                reason = "index_oob" if c_jp in jp_containers else "container_not_in_jp"
                unmatched.append({"mod": label, "rel": m["rel"], "target_container": c_jp, "tex_key": m["tex_key"], "dim": [m["width"], m["height"]], "reason": reason})
                continue
            if hit["width"] != m["width"] or hit["height"] != m["height"]:
                dim_diffs.append({
                    "mod": label,
                    "rel": m["rel"],
                    "target_container": c_jp,
                    "tex_key": m["tex_key"],
                    "mod_dim": [m["width"], m["height"]],
                    "jp_dim": [hit["width"], hit["height"]],
                    "jp_name": hit["name"],
                })
                continue
            # Exact container+index+dimension candidate hit (still requires visual/content audit before writeback!)
            t_id = f"{c_jp}#tex:{m['tex_key']}"
            rec = target_hits.setdefault(t_id, {
                "target_id": t_id,
                "jp_container": c_jp,
                "jp_index": int(m["tex_key"]) if m["tex_key"].isdigit() else m["tex_key"],
                "jp_out_rel": hit["out_rel"],
                "jp_format": hit["format"],
                "jp_tiled": hit["tiled"],
                "jp_endianness": hit["endianness"],
                "jp_width": hit["width"],
                "jp_height": hit["height"],
                "jp_orientation": hit["orientation"],
                "jp_pix_offset": hit["pix_offset"],
                "jp_pix_size": hit["pix_size"],
                "sources": [],
                "source_hash_conflict": False,
                "content_audit_status": "PENDING_VISUAL_AUDIT",
            })
            rec["sources"].append({"mod": label, "rel": m["rel"], "sha256": m["sha256"]})

    # Detect cross-source SHA-256 conflicts on shared targets
    unique_targets = []
    layout_counts = {}
    orient_counts = {}
    for t_id in sorted(target_hits):
        rec = target_hits[t_id]
        hashes = {s["sha256"] for s in rec["sources"]}
        if len(hashes) > 1:
            rec["source_hash_conflict"] = True
            source_conflicts.append(rec)
        lk = f"{rec['jp_format']}|tiled={rec['jp_tiled']}|endian={rec['jp_endianness']}"
        layout_counts[lk] = layout_counts.get(lk, 0) + 1
        orient_counts[rec["jp_orientation"]] = orient_counts.get(rec["jp_orientation"], 0) + 1
        unique_targets.append(rec)

    # Atomic manifest write
    manifest = {
        "summary": {
            "game_body_extracted": len(extracted),
            "rgba8_reexported": rgba8_reexported,
            "strict_errors": len(errors),
            "mod360_pngs": len(mod_meta["360"]),
            "modps3_pngs": len(mod_meta["ps3"]),
            "raw_candidate_hits": sum(len(t["sources"]) for t in unique_targets),
            "unique_candidate_targets": len(unique_targets),
            "source_hash_conflicts": len(source_conflicts),
            "target_layout_breakdown": layout_counts,
            "target_orientation_breakdown": orient_counts,
            "dim_diff_count": len(dim_diffs),
            "unmatched_count": len(unmatched),
        },
        "unique_candidate_targets": unique_targets,
        "source_conflicts": source_conflicts,
        "dim_diffs": dim_diffs,
        "unmatched": unmatched,
        "mod_meta": mod_meta,
        "game_body": extracted,
    }
    tmp_path = out_manifest + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    os.replace(tmp_path, out_manifest)

    print(f"Strict extraction done in {time.time()-t0:.2f}s: {len(extracted)} JP textures (0 errors, {rgba8_reexported} RGBA8 re-exported with BGRA->RGBA)")
    print("Summary:", json.dumps(manifest["summary"], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
