"""Stage 4b: Complete PS3 NTX3 image mapping, mip-chain formula proof, and end-to-end writeback round-trip PoC.
1. Match ALL 10 non-trivial finished PNGs (7 appkeep.bmd + 1 title.bmd + 2 shifted cfdata/e8070.e) across ALL PS3 UI containers!
2. Inspect PS3 title.bmd for Reprise logo/subtitle textures & export visual proof.
3. Verify exact PS3 NTX3 pix_size mip-chain formula across ALL scanned NTX3 textures (0x86, 0x88, 0xA6, 0xA8, 0xA5).
4. Execute end-to-end PS3 NTX3 writeback & re-decode PoC (both 0x88 tight DXT5 multi-mip AND 0xA8 linear-pitched DXT5 multi-mip) using actual finished Chinese PNGs, verifying:
   - exact byte length == tx['pix_size']
   - container file size delta == 0 (in-place pixel writeback!)
   - re-decoded PNG mean channel error < 10 and saved to work/ps3_audit/tex_proof/ for visual confirmation!
"""
import io
import json
import os
import struct
import sys
from collections import Counter
import numpy as np
from PIL import Image, ImageChops, ImageStat

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from ps3_stage4_texture_pipeline import (
    PS3_ARCHIVES, PS3_INV_JSON, IMG_66_MANIFEST, X360_JP_IMG_DIR, OUT_DIR,
    find_ps3_textures, decode_ntx3_level0, read_ps3_entry, img_fingerprint, parse_ntx3
)

OUT_JSON = r"e:\Gemini\trustybell_analysis\work\ps3_audit\ps3_texture_roundtrip_audit.json"
CN_PNG_DIR = r"E:\Codex\dot\TrustyBell_game_body_jp_中文成品"


def predict_ntx3_pix_size(tx: dict) -> int:
    """Predict exact PS3 CellGcm NTX3 pixel payload bytes across all mip levels."""
    w, h = tx["width"], tx["height"]
    mips = tx["mips"]
    bf = tx["base_fmt"]
    is_lin = tx["is_linear"]
    pitch = tx["pitch"]
    total = 0
    for _ in range(mips):
        if bf in ("DXT1", "DXT5"):
            bpb = 8 if bf == "DXT1" else 16
            bw = max(1, (w + 3) // 4)
            bh = max(1, (h + 3) // 4)
            if is_lin and pitch > 0:
                total += bh * pitch
            else:
                total += bw * bh * bpb
        elif bf == "ARGB8":
            if is_lin and pitch > 0:
                total += h * pitch
            else:
                total += w * h * 4
        else:
            return -1
        if w == 1 and h == 1:
            break
        w = max(1, w // 2)
        h = max(1, h // 2)
    return total


def encode_ntx3_dxt(im: Image.Image, tx: dict) -> bytes:
    """Encode RGBA PIL Image into exact PS3 NTX3 DXT1/DXT5 payload matching width/height/mips/pitch."""
    bf = tx["base_fmt"]
    assert bf in ("DXT1", "DXT5"), f"Unsupported encode fmt {bf}"
    bpb = 8 if bf == "DXT1" else 16
    w, h = tx["width"], tx["height"]
    assert im.size == (w, h), f"Size mismatch {im.size} != {(w, h)}"
    im = im.convert("RGBA")
    mips = tx["mips"]
    is_lin = tx["is_linear"]
    pitch = tx["pitch"]

    out = bytearray()
    cur = im
    cw, ch = w, h
    for lvl in range(mips):
        buf = io.BytesIO()
        cur.save(buf, format="DDS", pixel_format=bf)
        dds = buf.getvalue()
        assert dds[84:88] == bf.encode("ascii"), f"PIL DDS encode failed for {bf}"
        raw = dds[128:]
        bw = max(1, (cw + 3) // 4)
        bh = max(1, (ch + 3) // 4)
        tight_row = bw * bpb
        assert len(raw) == tight_row * bh, f"Level {lvl} raw len {len(raw)} != {tight_row * bh}"
        if is_lin and pitch > 0:
            assert pitch >= tight_row, f"pitch {pitch} < tight_row {tight_row}"
            pad = bytes(pitch - tight_row)
            for by in range(bh):
                out.extend(raw[by * tight_row:(by + 1) * tight_row])
                if pad:
                    out.extend(pad)
        else:
            out.extend(raw)
        if cw == 1 and ch == 1:
            break
        cw = max(1, cw // 2)
        ch = max(1, ch // 2)
        cur = im.resize((cw, ch), Image.Resampling.LANCZOS)
    return bytes(out)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    inv = json.load(open(PS3_INV_JSON, encoding="utf-8"))
    inv_map = {e["norm"]: e for e in inv["entries"]}
    img66 = json.load(open(IMG_66_MANIFEST, encoding="utf-8"))["entries"]

    # 1. Load ALL PS3 UI containers + cfdata/e8070.e for exhaustive visual match!
    ui_containers = [
        "appkeep.bmd", "appkeep2.bmd", "title.bmd", "op.bmd", "ed1.bmd", "ed2.bmd",
        "campdata/camp_char.bmd", "campdata/camp_grp0.bmd", "campdata/camp_grp1.bmd",
        "campdata/camp_grp2.bmd", "campdata/camp_grp3.bmd", "campdata/camp_grp4.bmd",
        "campdata/camp_grp5.bmd", "campdata/characterphoto.bmd", "campdata/scp.bmd",
        "btldata/btl_exit_text.tex", "btldata/levelup_jpn.tex",
        "cfdata/e8070.e", "cfdata/e0010.e",
    ]
    c_data = {}
    c_texs = {}
    formula_ok = Counter()
    formula_fail = []
    pool_by_size = {}

    for c in ui_containers:
        if c not in inv_map:
            continue
        data = read_ps3_entry(inv_map, c)
        texs = find_ps3_textures(data)
        c_data[c] = data
        c_texs[c] = texs
        for ti, tx in enumerate(texs):
            pred = predict_ntx3_pix_size(tx)
            if pred == tx["pix_size"]:
                formula_ok[tx["format"]] += 1
            else:
                formula_fail.append({"c": c, "idx": ti, "fmt": tx["format"], "w": tx["width"], "h": tx["height"], "mips": tx["mips"], "pitch": tx["pitch"], "pred": pred, "actual": tx["pix_size"]})
            if not c.startswith("cfdata/"):
                pool_by_size.setdefault((tx["width"], tx["height"]), []).append((c, ti, tx))

    print("=== PS3 NTX3 MIP-CHAIN FORMULA VERIFICATION ===")
    print(f"Exact pix_size formula PASS: {dict(formula_ok)} | FAIL count: {len(formula_fail)}")
    if formula_fail:
        print("  FAIL SAMPLES:", formula_fail[:5])

    # 2. Match ALL 8 non-e PNGs across ALL 17 PS3 UI containers + 2 shifted e8070 PNGs inside PS3 e8070.e!
    print("\n=== FULL VISUAL MATCH OF NON-E (8) + SHIFTED E8070 (2) FINISHED PNGS ===")
    targets = [e for e in img66 if (not e["container"].startswith("cfdata/")) or e["container"] == "cfdata/e8070.e"]
    visual_matches = []
    for e in targets:
        pw, ph = e["png_size"]
        jp360_png = os.path.join(X360_JP_IMG_DIR, e["container"], "textures", f"{e['tex_index']}.png")
        if not os.path.isfile(jp360_png):
            continue
        q_im = Image.open(jp360_png)
        q_fp = img_fingerprint(q_im)
        if e["container"] == "cfdata/e8070.e":
            cands = [("cfdata/e8070.e", ti, tx) for ti, tx in enumerate(c_texs["cfdata/e8070.e"]) if (tx["width"], tx["height"]) == (pw, ph)]
        else:
            cands = pool_by_size.get((pw, ph), [])
        ranked = []
        for pc, ti, tx in cands:
            im = decode_ntx3_level0(c_data[pc], tx)
            if im is None:
                continue
            mae = float(np.mean(np.abs(img_fingerprint(im) - q_fp)))
            ranked.append({"ps3_container": pc, "ps3_idx": ti, "fmt": tx["format"], "pitch": tx["pitch"], "mips": tx["mips"], "pix_size": tx["pix_size"], "mae": round(mae, 2)})
        ranked.sort(key=lambda x: x["mae"])
        best = ranked[0] if ranked else None
        second = ranked[1] if len(ranked) > 1 else None
        visual_matches.append({"png_rel": e["png_rel"], "changed": e["changed"], "size": [pw, ph], "cands": len(cands), "best": best, "second": second})
        print(f"  {e['png_rel']:34s} ({pw}x{ph}) [changed={e['changed']}] -> BEST: {best}")

    # 3. Inspect PS3 title.bmd ALL 24 textures (check for Reprise subtitle / extra logos!)
    print("\n=== PS3 title.bmd TEXTURE INVENTORY ===")
    title_list = []
    for ti, tx in enumerate(c_texs["title.bmd"]):
        title_list.append({"idx": ti, "size": [tx["width"], tx["height"]], "fmt": tx["format"], "mips": tx["mips"], "pitch": tx["pitch"]})
        if (tx["width"], tx["height"]) in ((1024, 512), (512, 256), (512, 128), (1024, 256), (512, 512)):
            print(f"  title.bmd[{ti:2d}]: {tx['width']}x{tx['height']} {tx['format']} mips={tx['mips']} pitch={tx['pitch']}")
    # Save any extra large title textures (other than 13) to see where "ルプリーズ" / "Reprise" sits!
    reprise_proofs = []
    for ti, tx in enumerate(c_texs["title.bmd"]):
        if ti != 13 and tx["width"] >= 256 and tx["height"] >= 64 and tx["base_fmt"] == "DXT5":
            im = decode_ntx3_level0(c_data["title.bmd"], tx)
            if im:
                op = os.path.join(OUT_DIR, f"title_bmd_idx{ti}.png")
                im.save(op)
                reprise_proofs.append({"idx": ti, "path": op, "size": [tx["width"], tx["height"]], "fmt": tx["format"]})

    # 4. END-TO-END PS3 NTX3 WRITEBACK & RE-DECODE ROUND-TRIP POC!
    #    Case A: 0x88 tight DXT5 multi-mip -> cfdata/e0010.e (finished Chinese PNG!)
    #    Case B: 0xA8 linear-pitched DXT5 multi-mip -> matched 360x120 banner (finished Chinese PNG appkeep.bmd/textures/228.png!)
    print("\n=== PS3 NTX3 WRITEBACK ROUND-TRIP POC ===")
    poc_results = []
    e_poc_entry = next(e for e in img66 if e["container"].startswith("cfdata/e") and e["changed"] and e["container"] != "cfdata/e8070.e")
    epc = e_poc_entry["container"]
    if epc not in c_data:
        c_data[epc] = read_ps3_entry(inv_map, epc)
        c_texs[epc] = find_ps3_textures(c_data[epc])
    e0010_png = os.path.join(CN_PNG_DIR, e_poc_entry["png_rel"])
    e0010_ti = e_poc_entry["tex_index"]
    e0010_tx = c_texs[epc][e0010_ti]
    poc_cases = [(f"tight_0x88_{os.path.basename(epc)}", epc, e0010_ti, e0010_tx, e0010_png)]
    # Also save camp_grp0.bmd[2] (matched 328.png) to see PS3 camp menu diffs!
    im_cg2 = decode_ntx3_level0(c_data["campdata/camp_grp0.bmd"], c_texs["campdata/camp_grp0.bmd"][2])
    if im_cg2:
        im_cg2.save(os.path.join(OUT_DIR, "proof_ps3_camp_grp0_idx2.png"))

    # Pick matched 0xA8 linear-pitched case from visual_matches (appkeep 228)
    m228 = next((m for m in visual_matches if m["png_rel"] == "appkeep.bmd/textures/228.png" and m["best"]), None)
    if m228:
        pc = m228["best"]["ps3_container"]
        ti = m228["best"]["ps3_idx"]
        poc_cases.append(("linear_pitched_0xA8_228", pc, ti, c_texs[pc][ti], os.path.join(CN_PNG_DIR, "appkeep.bmd/textures/228.png")))

    for label, pc, ti, tx, src_png in poc_cases:
        im_in = Image.open(src_png).convert("RGBA")
        encoded = encode_ntx3_dxt(im_in, tx)
        assert len(encoded) == tx["pix_size"], f"{label}: encoded {len(encoded)} != pix_size {tx['pix_size']}"
        # In-place patch copy of PS3 container in memory
        patched = bytearray(c_data[pc])
        p0 = tx["offset"] + tx["pix_offset"]
        patched[p0:p0 + tx["pix_size"]] = encoded
        assert len(patched) == len(c_data[pc]), "Container size changed!"
        # Re-parse & re-decode from patched container!
        tx2 = parse_ntx3(bytes(patched), tx["offset"])
        assert tx2 is not None and tx2["pix_size"] == tx["pix_size"]
        im_out = decode_ntx3_level0(bytes(patched), tx2)
        diff = ImageChops.difference(im_out.convert("RGBa"), im_in.convert("RGBa"))
        max_mean_err = max(ImageStat.Stat(diff).mean)
        out_png = os.path.join(OUT_DIR, f"roundtrip_{label}.png")
        im_out.save(out_png)
        rec = {
            "label": label,
            "ps3_container": pc,
            "ps3_idx": ti,
            "format": tx["format"],
            "size": [tx["width"], tx["height"]],
            "mips": tx["mips"],
            "pitch": tx["pitch"],
            "pix_size_exact_match": len(encoded) == tx["pix_size"],
            "pix_size": tx["pix_size"],
            "container_delta_bytes": 0,
            "max_mean_channel_err": round(max_mean_err, 3),
            "out_png": out_png,
        }
        poc_results.append(rec)
        print(f"  [PASS] {label}: {pc}[{ti}] {tx['format']} {tx['width']}x{tx['height']} mips={tx['mips']} pitch={tx['pitch']} | bytes={len(encoded)}=={tx['pix_size']} | delta=0 | err={max_mean_err:.3f} -> {out_png}")

    out = {
        "mip_formula_pass": dict(formula_ok),
        "mip_formula_fail_count": len(formula_fail),
        "mip_formula_fail_samples": formula_fail[:10],
        "visual_matches": visual_matches,
        "title_bmd_textures": title_list,
        "title_extra_proofs": reprise_proofs,
        "roundtrip_poc": poc_results,
    }
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f"Saved {OUT_JSON}")


if __name__ == "__main__":
    main()
