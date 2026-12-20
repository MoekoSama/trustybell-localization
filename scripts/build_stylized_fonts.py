"""Build complete, custom stylized Xbox 360 Trusty Bell fonts (p1.fnt and p1_g.fnt)
for the completed new proofread Chinese corpus (15,072 proofread + 1,672 JP fallback = 16,744 records).

Features:
- Redraws BC (0x21..0x7E excluding 0x5C) ASCII letters, digits, and punctuation in matching stylized fonts
  calibrated to JP original horizontal centering (x_center=24) and baseline (y=41 for p1, y=42 for p1_g),
  while preserving ALL original JP UI/control icons (0x01..0x1B, 0x5C, 0x80, 0xA0..0xDF, 0xFD..0xFF).
- Redraws MBC Hanzi (all 2,887), fullwidth Latin/digits, and Chinese/fullwidth punctuation in:
    * p1.fnt   : LXGW WenKai Medium (v1.530, SIL OFL 1.1) — hand-brushed calligraphic storybook style
    * p1_g.fnt : Noto Sans SC Bold (SIL OFL 1.1) — clean bold UI Gothic style
  using true font baseline alignment (no floating commas/periods!) and preserving JP 0x8140 space,
  Kana, and game symbols/pictograms.
- Verifies stride (w>>2)+1, zero clipping, zero blank non-space glyphs, 100% coverage of all 16,744 records,
  byte-exact round-trip parse, and renders visual QA contact sheets + simulated in-game dialogue renders.
"""
import hashlib
import json
import os
import re
import struct
import sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\scripts")
from decode_fonts_verified import parse_font, decode_glyph, verify_all_glyphs

JP_P1 = r"e:\Gemini\trustybell_analysis\work\jp_unpacked\p1.fnt"
JP_G = r"e:\Gemini\trustybell_analysis\work\jp_unpacked\p1_g.fnt"
CHARMAP_JSON = r"e:\Gemini\trustybell_analysis\output\font_rebuild\new_charmap.json"
JP_TEXT_JSON = r"e:\Gemini\trustybell_analysis\work\jp_text_all.json"
PROOFREAD_JSON = r"e:\Gemini\trustybell_translation_pack_edit\exported_human_proofread.json"

WENKAI_MED = r"e:\Gemini\trustybell_analysis\work\fonts_src\LXGWWenKai-Medium.ttf"
NOTO_VF = r"C:\Windows\Fonts\NotoSansSC-VF.ttf"

OUT_DIR = r"e:\Gemini\trustybell_analysis\output\font_rebuild"
QA_DIR = os.path.join(OUT_DIR, "qa_sheets")
MANIFEST_JSON = r"e:\Gemini\trustybell_analysis\output\porting_audit\font_rebuild_manifest.json"

REDRAW_PUNCT_SET = set("，。、：；！？…—―‘’“”（）【】《》「」『』～·・×％＆．＋－／")
TAG_RE = re.compile(r"<[^>]*>|\\n")


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def encode_glyph_2bpp(img_l: Image.Image) -> bytes:
    """Encode 48x48 L-mode image into Trusty Bell FONT 2bpp glyph record using NumPy (no Pillow deprecation)."""
    arr = np.asarray(img_l, dtype=np.uint8)
    h_full, w_full = arr.shape
    q = np.zeros_like(arr, dtype=np.uint8)
    q[(arr >= 44) & (arr < 110)] = 1
    q[(arr >= 110) & (arr < 178)] = 2
    q[arr >= 178] = 3

    ys, xs = np.nonzero(q)
    if len(xs) == 0:
        return None  # caller decides how to handle blank glyph!

    x0, x1 = int(xs.min()), int(xs.max())
    y0, y1 = int(ys.min()), int(ys.max())
    gw = x1 - x0 + 1
    gh = y1 - y0 + 1
    assert 0 <= x0 and x0 + gw <= w_full and 0 <= y0 and y0 + gh <= h_full
    stride = (gw >> 2) + 1
    out = bytearray([x0, y0, gw, gh])
    sub = q[y0:y1 + 1, x0:x1 + 1]
    for ry in range(gh):
        row = sub[ry]
        rb = bytearray(stride)
        for rx in range(gw):
            v = int(row[rx])
            if v:
                rb[rx >> 2] |= (v << (6 - 2 * (rx & 3)))
        out.extend(rb)
    assert len(out) == 4 + stride * gh
    return bytes(out)


def extract_raw_glyph(pf: dict, code: int, is_bc: bool) -> bytes:
    gmap = pf["bc_glyphs"] if is_bc else pf["mbc_glyphs"]
    o = gmap[code]
    d = pf["data"]
    w, h = d[o + 2], d[o + 3]
    sz = 4 + ((w >> 2) + 1) * h
    return d[o:o + sz]


def render_bc_char(ch: str, font: ImageFont.FreeTypeFont, baseline_y: int) -> bytes:
    """Render single-byte ASCII char centered at x=24 on fixed baseline_y, clamped cleanly within 48x48."""
    # Draw onto a larger scratch canvas first so nothing clips before clamping!
    pad = 16
    scratch = Image.new("L", (48 + pad * 2, 48 + pad * 2), 0)
    dr = ImageDraw.Draw(scratch)
    # Draw with anchor="ls" at (pad + 24, pad + baseline_y) -> horizontally center by bbox!
    bb = dr.textbbox((0, 0), ch, font=font, anchor="ls")
    bw = bb[2] - bb[0]
    x_draw = pad + (48 - bw) // 2 - bb[0]
    y_draw = pad + baseline_y
    dr.text((x_draw, y_draw), ch, fill=255, font=font, anchor="ls")

    arr = np.asarray(scratch, dtype=np.uint8)
    ys, xs = np.nonzero(arr >= 44)
    if len(xs) == 0:
        return None
    bx0, bx1 = int(xs.min()) - pad, int(xs.max()) - pad
    by0, by1 = int(ys.min()) - pad, int(ys.max()) - pad

    # Shift minimally ONLY if ink crosses 0..47 boundary
    dx = 0
    if bx0 < 0:
        dx = -bx0
    elif bx1 >= 48:
        dx = 47 - bx1
    dy = 0
    if by0 < 0:
        dy = -by0
    elif by1 >= 48:
        dy = 47 - by1

    # If glyph is taller or wider than 48px, gently scale to fit
    gw, gh = bx1 - bx0 + 1, by1 - by0 + 1
    if gw > 46 or gh > 46:
        crop = scratch.crop((bx0 + pad, by0 + pad, bx1 + pad + 1, by1 + pad + 1))
        scale = min(46.0 / gw, 46.0 / gh)
        nw, nh = max(1, int(round(gw * scale))), max(1, int(round(gh * scale)))
        crop = crop.resize((nw, nh), Image.Resampling.LANCZOS)
        final = Image.new("L", (48, 48), 0)
        final.paste(crop, ((48 - nw) // 2, min(47 - nh, max(0, baseline_y - nh))))
        return encode_glyph_2bpp(final)

    final = Image.new("L", (48, 48), 0)
    # Copy shifted region from scratch
    sx0 = pad - dx
    sy0 = pad - dy
    final.paste(scratch.crop((sx0, sy0, sx0 + 48, sy0 + 48)), (0, 0))
    return encode_glyph_2bpp(final)


def render_mbc_char(ch: str, font: ImageFont.FreeTypeFont, baseline_y: int, is_punct: bool = False) -> bytes:
    """Render fullwidth MBC glyph (Hanzi, fullwidth Latin/digits, Chinese punctuation) with true baseline alignment."""
    pad = 16
    scratch = Image.new("L", (48 + pad * 2, 48 + pad * 2), 0)
    dr = ImageDraw.Draw(scratch)

    # Special optical handling for em-dash '—' / '―' so double em-dash '——' spans full 48px cleanly!
    if ch in ("—", "―"):
        bb = dr.textbbox((0, 0), ch, font=font, anchor="ls")
        bw = max(1, bb[2] - bb[0])
        dr.text((pad + (48 - bw) // 2 - bb[0], pad + baseline_y), ch, fill=255, font=font, anchor="ls")
        arr = np.asarray(scratch, dtype=np.uint8)
        ys, xs = np.nonzero(arr >= 44)
        if len(xs) > 0:
            crop = scratch.crop((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))
            ch_h = crop.size[1]
            # Stretch cleanly to 46px wide (48px cell -> 1px sidebearing, seamless '——')
            crop_w = crop.resize((46, ch_h), Image.Resampling.LANCZOS)
            final = Image.new("L", (48, 48), 0)
            final.paste(crop_w, (1, (48 - ch_h) // 2))
            return encode_glyph_2bpp(final)

    if is_punct:
        # Use em-box advance width placement (preserve optical corner positions of ，。、「」『』“”‘’（）【】《》!)
        # Measure em-square via '国' to anchor horizontally in 48x48
        adv = font.getlength(ch)
        if adv <= 0:
            adv = 44.0
        # Center the glyph's advance box in 48px, drawing at true baseline_y!
        x_origin = pad + int(round((48.0 - adv) / 2.0))
        dr.text((x_origin, pad + baseline_y), ch, fill=255, font=font, anchor="ls")
    else:
        # Hanzi & fullwidth Latin/digits: horizontally center optical ink bbox, keep true baseline_y!
        bb = dr.textbbox((0, 0), ch, font=font, anchor="ls")
        bw = bb[2] - bb[0]
        x_draw = pad + (48 - bw) // 2 - bb[0]
        dr.text((x_draw, pad + baseline_y), ch, fill=255, font=font, anchor="ls")

    arr = np.asarray(scratch, dtype=np.uint8)
    ys, xs = np.nonzero(arr >= 44)
    if len(xs) == 0:
        return None
    bx0, bx1 = int(xs.min()) - pad, int(xs.max()) - pad
    by0, by1 = int(ys.min()) - pad, int(ys.max()) - pad
    gw, gh = bx1 - bx0 + 1, by1 - by0 + 1

    if gw > 46 or gh > 46:
        crop = scratch.crop((bx0 + pad, by0 + pad, bx1 + pad + 1, by1 + pad + 1))
        scale = min(46.0 / gw, 46.0 / gh)
        nw, nh = max(1, int(round(gw * scale))), max(1, int(round(gh * scale)))
        crop = crop.resize((nw, nh), Image.Resampling.LANCZOS)
        final = Image.new("L", (48, 48), 0)
        final.paste(crop, ((48 - nw) // 2, (48 - nh) // 2))
        return encode_glyph_2bpp(final)

    dx = 0
    if bx0 < 1:
        dx = 1 - bx0
    elif bx1 > 46:
        dx = 46 - bx1
    dy = 0
    if by0 < 1:
        dy = 1 - by0
    elif by1 > 46:
        dy = 46 - by1

    sx0 = pad - dx
    sy0 = pad - dy
    final = scratch.crop((sx0, sy0, sx0 + 48, sy0 + 48))
    return encode_glyph_2bpp(final)


def serialize_bc_section(bc_glyph_map: dict) -> bytes:
    """Serialize 'BC  ' section: 'BC  ' + u32 size + u32[256] offsets (relative to BC start) + blobs padded to 4B."""
    offsets = [0] * 256
    blobs = bytearray()
    cur_off = 8 + 1024
    for code in sorted(bc_glyph_map.keys()):
        assert 0 <= code < 256
        gb = bc_glyph_map[code]
        offsets[code] = cur_off
        blobs.extend(gb)
        cur_off += len(gb)
    if len(blobs) % 4 != 0:
        blobs.extend(b"\x00" * (4 - (len(blobs) % 4)))
    bc_size = 8 + 1024 + len(blobs)
    return b"BC  " + struct.pack(">I", bc_size) + struct.pack(">256I", *offsets) + bytes(blobs)


def serialize_full_font(cell_w: int, cell_h: int, pal: list, bc_glyph_map: dict, mbc_glyph_map: dict) -> bytes:
    bc_section = serialize_bc_section(bc_glyph_map)
    codes = sorted(mbc_glyph_map.keys())
    n = len(codes)

    tabl_body = struct.pack(f">{n}H", *codes)
    if len(tabl_body) % 4 != 0:
        tabl_body += b"\x00" * (4 - (len(tabl_body) % 4))
    tabl_chunk = b"TABL" + struct.pack(">I", 8 + len(tabl_body)) + tabl_body

    offs_table_size = n * 4
    cur_off = 8 + offs_table_size
    offsets = []
    blobs = bytearray()
    for c in codes:
        offsets.append(cur_off)
        gb = mbc_glyph_map[c]
        blobs.extend(gb)
        cur_off += len(gb)
    if len(blobs) % 4 != 0:
        blobs.extend(b"\x00" * (4 - (len(blobs) % 4)))
    data_chunk = b"DATA" + struct.pack(">I", 8 + offs_table_size + len(blobs)) + struct.pack(f">{n}I", *offsets) + bytes(blobs)

    mbc_chunk = b"MBC " + struct.pack(">II", 12 + len(tabl_chunk) + len(data_chunk), n) + tabl_chunk + data_chunk
    total_size = 20 + len(bc_section) + len(mbc_chunk)
    hdr = b"FONT" + struct.pack(">IHHHH", total_size, 0x0100, 0x0200, cell_w, cell_h) + bytes(pal)
    return hdr + bc_section + mbc_chunk


def is_hanzi(ch: str) -> bool:
    o = ord(ch)
    return (0x4E00 <= o <= 0x9FFF) or (0x3400 <= o <= 0x4DBF)


def is_fullwidth_alnum(ch: str) -> bool:
    o = ord(ch)
    return (0xFF10 <= o <= 0xFF19) or (0xFF21 <= o <= 0xFF3A) or (0xFF41 <= o <= 0xFF5A)


def build_one_font(label: str, jp_path: str, ttf_path: str, variation: str,
                   mbc_px: int, mbc_baseline: int, bc_px: int, bc_baseline: int,
                   charmap: dict, out_path: str) -> dict:
    jp_pf = parse_font(jp_path)
    f_mbc = ImageFont.truetype(ttf_path, mbc_px)
    f_bc = ImageFont.truetype(ttf_path, bc_px)
    if variation:
        f_mbc.set_variation_by_name(variation)
        f_bc.set_variation_by_name(variation)

    # 1. Build BC section: preserve all JP icons/kana/0x5C; redraw 0x21..0x7E (excl 0x5C)
    bc_map = {}
    bc_redrawn = 0
    bc_preserved = 0
    for c in sorted(jp_pf["bc_glyphs"].keys()):
        if 0x21 <= c <= 0x7E and c != 0x5C:
            rec = render_bc_char(chr(c), f_bc, bc_baseline)
            assert rec is not None, f"Blank BC render for 0x{c:02X} ({chr(c)!r}) in {label}"
            bc_map[c] = rec
            bc_redrawn += 1
        else:
            bc_map[c] = extract_raw_glyph(jp_pf, c, is_bc=True)
            bc_preserved += 1
    # Also ensure any printable ASCII in 0x21..0x7E (excl 0x5C) missing in JP is still rendered
    for c in range(0x21, 0x7F):
        if c == 0x5C or c in bc_map:
            continue
        rec = render_bc_char(chr(c), f_bc, bc_baseline)
        if rec is not None:
            bc_map[c] = rec
            bc_redrawn += 1

    # 2. Build MBC section
    mbc_map = {}
    stats = {"hanzi_redrawn": 0, "fw_alnum_redrawn": 0, "punct_redrawn": 0, "jp_preserved": 0, "ttf_fallback_to_jp": 0}
    for hex_c, entry in charmap["code_to_entry"].items():
        code = int(hex_c, 16)
        ch = entry["char"]
        if code == 0x8140:
            # Preserve exact fullwidth space (0,0,48,48) zero bitmap from JP
            mbc_map[code] = extract_raw_glyph(jp_pf, 0x8140, is_bc=False)
            stats["jp_preserved"] += 1
            continue

        should_redraw = False
        is_punct = False
        if ch:
            if is_hanzi(ch):
                should_redraw = True
                kind = "hanzi_redrawn"
            elif is_fullwidth_alnum(ch):
                should_redraw = True
                kind = "fw_alnum_redrawn"
            elif ch in REDRAW_PUNCT_SET:
                should_redraw = True
                is_punct = True
                kind = "punct_redrawn"
            elif code not in jp_pf["mbc_glyphs"]:
                should_redraw = True
                kind = "punct_redrawn"

        if should_redraw:
            rec = render_mbc_char(ch, f_mbc, mbc_baseline, is_punct=is_punct)
            if rec is None:
                # Fallback to JP if available
                assert code in jp_pf["mbc_glyphs"], f"Blank MBC glyph 0x{code:04X} ({ch!r}) with no JP fallback!"
                mbc_map[code] = extract_raw_glyph(jp_pf, code, is_bc=False)
                stats["ttf_fallback_to_jp"] += 1
            else:
                mbc_map[code] = rec
                stats[kind] += 1
        else:
            assert code in jp_pf["mbc_glyphs"], f"Expected JP glyph for 0x{code:04X} ({ch!r}) in {label}"
            mbc_map[code] = extract_raw_glyph(jp_pf, code, is_bc=False)
            stats["jp_preserved"] += 1

    # 3. Validate EVERY single glyph record in BC and MBC (bounds, stride, width%4 edge cases!)
    w_mod4_checked = 0
    for sec_name, gmap in [("BC", bc_map), ("MBC", mbc_map)]:
        for c, rec in gmap.items():
            x, y, w, h = rec[0], rec[1], rec[2], rec[3]
            stride = (w >> 2) + 1
            assert len(rec) == 4 + stride * h, f"Bad record size in {label} {sec_name} 0x{c:x}"
            assert 0 <= x < 48 and 0 <= y < 48 and 1 <= w <= 48 and 1 <= h <= 48, f"Bad bounds in {label} {sec_name} 0x{c:x}: {(x,y,w,h)}"
            assert x + w <= 48 and y + h <= 48, f"Clipped glyph in {label} {sec_name} 0x{c:x}: {(x,y,w,h)}"
            if w % 4 == 0:
                w_mod4_checked += 1
            # Non-space glyph must have non-zero bitmap
            if not (sec_name == "MBC" and c == 0x8140) and not (sec_name == "BC" and c in (0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x0B, 0x0C, 0x0E, 0x0F, 0x80, 0xA0)):
                if any(b != 0 for b in rec[4:]) is False:
                    # Check if JP original was also blank (rare control icon)
                    if not (c in (jp_pf["bc_glyphs"] if sec_name == "BC" else jp_pf["mbc_glyphs"])):
                        raise AssertionError(f"Blank rendered glyph {label} {sec_name} 0x{c:x}")

    raw_out = serialize_full_font(jp_pf["cell_w"], jp_pf["cell_h"], jp_pf["pal"], bc_map, mbc_map)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(raw_out)

    # 4. Re-parse and verify round-trip!
    pf_check = parse_font(out_path)
    verify_all_glyphs(pf_check, f"REBUILT_{label}")
    assert len(pf_check["mbc_codes"]) == len(mbc_map)
    assert len(pf_check["bc_glyphs"]) == len(bc_map)

    # Measure rebuilt metrics (BC A-Z, MBC Hanzi)
    d = pf_check["data"]
    az_y2 = [d[pf_check["bc_glyphs"][c] + 1] + d[pf_check["bc_glyphs"][c] + 3] for c in range(0x41, 0x5B)]
    az_xc = [d[pf_check["bc_glyphs"][c]] + d[pf_check["bc_glyphs"][c] + 2] / 2.0 for c in range(0x41, 0x5B)]
    hz_codes = [int(h, 16) for h, e in charmap["code_to_entry"].items() if e["char"] and is_hanzi(e["char"])]
    hz_w = [d[pf_check["mbc_glyphs"][c] + 2] for c in hz_codes]
    hz_h = [d[pf_check["mbc_glyphs"][c] + 3] for c in hz_codes]

    jp_size = os.path.getsize(jp_path)
    return {
        "label": label,
        "output_path": out_path,
        "sha256": sha256_bytes(raw_out),
        "source_ttf": ttf_path,
        "variation": variation,
        "params": {"mbc_px": mbc_px, "mbc_baseline": mbc_baseline, "bc_px": bc_px, "bc_baseline": bc_baseline},
        "rebuilt_bytes": len(raw_out),
        "jp_original_bytes": jp_size,
        "delta_bytes_vs_jp": len(raw_out) - jp_size,
        "bc_total_glyphs": len(bc_map),
        "bc_redrawn": bc_redrawn,
        "bc_preserved": bc_preserved,
        "mbc_total_glyphs": len(mbc_map),
        "mbc_breakdown": stats,
        "width_mod4_glyphs_verified": w_mod4_checked,
        "metrics_verified": {
            "bc_AZ_avg_baseline_y2": round(float(np.mean(az_y2)), 2),
            "bc_AZ_avg_x_center": round(float(np.mean(az_xc)), 2),
            "mbc_hanzi_avg_w": round(float(np.mean(hz_w)), 2),
            "mbc_hanzi_avg_h": round(float(np.mean(hz_h)), 2),
        },
    }


def verify_100pct_corpus_coverage(p1_path: str, g_path: str, charmap: dict) -> dict:
    p1 = parse_font(p1_path)
    pg = parse_font(g_path)
    ch2code = {e["char"]: int(h, 16) for h, e in charmap["code_to_entry"].items() if e["char"]}

    jp_records = json.load(open(JP_TEXT_JSON, encoding="utf-8"))["records"]
    pr_raw = json.load(open(PROOFREAD_JSON, encoding="utf-8"))["entries"]
    pr_map = {}
    for it in pr_raw:
        fpart, rest = it["stable_id"].split("#text:", 1)
        bpart, _lang, idpart = rest.split("/", 2)
        pr_map[(fpart.lower().replace("\\", "/"), int(bpart), int(idpart))] = it["new_proofread"]

    missing_bc = set()
    missing_mbc = set()
    checked_chars = 0
    for rec in jp_records:
        k = (rec["file"].lower().replace("\\", "/"), int(rec["blob"]), int(rec["id"]))
        if k in pr_map and pr_map[k] != "":
            vis = TAG_RE.sub("", pr_map[k])
            for ch in vis:
                o = ord(ch)
                if o == 0x20:
                    continue
                checked_chars += 1
                if o < 0x80:
                    if o not in p1["bc_glyphs"] or o not in pg["bc_glyphs"]:
                        missing_bc.add(ch)
                else:
                    c = ch2code.get(ch)
                    if c is None or c not in p1["mbc_glyphs"] or c not in pg["mbc_glyphs"]:
                        missing_mbc.add(ch)
        else:
            raw = bytes.fromhex(rec["jp_hex"])
            # Strip <...> and \n from raw bytes
            i = 0
            n = len(raw)
            while i < n:
                if raw[i] == 0x3C:  # '<'
                    end = raw.find(b">", i + 1)
                    if end != -1:
                        i = end + 1
                        continue
                if raw[i:i+2] == b"\\n":
                    i += 2
                    continue
                b = raw[i]
                if (0x81 <= b <= 0x9F) or (0xE0 <= b <= 0xFC):
                    if i + 1 < n:
                        code = (b << 8) | raw[i + 1]
                        checked_chars += 1
                        if code not in p1["mbc_glyphs"] or code not in pg["mbc_glyphs"]:
                            missing_mbc.add(f"0x{code:04X}")
                        i += 2
                        continue
                else:
                    if b > 0x20:
                        checked_chars += 1
                        if b not in p1["bc_glyphs"] or b not in pg["bc_glyphs"]:
                            missing_bc.add(f"0x{b:02X}")
                i += 1

    assert not missing_bc and not missing_mbc, f"Missing glyphs! BC={missing_bc}, MBC={missing_mbc}"
    return {
        "total_records_checked": len(jp_records),
        "total_visible_glyph_instances_checked": checked_chars,
        "missing_bc": sorted(missing_bc),
        "missing_mbc": sorted(missing_mbc),
        "coverage_100pct": True,
    }


def render_qa_sheets(p1_path: str, g_path: str, charmap: dict):
    os.makedirs(QA_DIR, exist_ok=True)
    jp_p1 = parse_font(JP_P1)
    jp_g = parse_font(JP_G)
    new_p1 = parse_font(p1_path)
    new_g = parse_font(g_path)
    lbl = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 16)
    ch2code = {e["char"]: int(h, 16) for h, e in charmap["code_to_entry"].items() if e["char"]}

    # Sheet 1: BC ASCII (0x21..0x7E) comparison — JP vs Rebuilt p1 & p1_g with baseline line
    ascii_codes = [c for c in range(0x21, 0x7F)]
    cols = 32
    rows_per = (len(ascii_codes) + cols - 1) // cols
    block_h = rows_per * 48 + 30
    img1 = Image.new("RGB", (cols * 48 + 16, block_h * 4 + 16), (18, 20, 26))
    dr1 = ImageDraw.Draw(img1)
    sets = [
        ("JP Original p1.fnt BC (0x21..0x7E) — baseline y=41", jp_p1, 41),
        ("REBUILT p1.fnt BC (LXGW WenKai Medium) — baseline y=41", new_p1, 41),
        ("JP Original p1_g.fnt BC (0x21..0x7E) — baseline y=42", jp_g, 42),
        ("REBUILT p1_g.fnt BC (Noto Sans SC Bold) — baseline y=42", new_g, 42),
    ]
    for s_idx, (title, pf, bl) in enumerate(sets):
        yt = 8 + s_idx * block_h
        dr1.text((8, yt), title, fill=(255, 220, 120), font=lbl)
        for i, c in enumerate(ascii_codes):
            cx = 8 + (i % cols) * 48
            cy = yt + 24 + (i // cols) * 48
            if c in pf["bc_glyphs"]:
                g, _ = decode_glyph(pf["data"], pf["bc_glyphs"][c])
                img1.paste(g.convert("RGB"), (cx, cy))
            dr1.rectangle([cx, cy, cx + 47, cy + 47], outline=(40, 45, 55))
            dr1.line([cx, cy + bl, cx + 47, cy + bl], fill=(120, 45, 45))
    p_qa1 = os.path.join(QA_DIR, "qa_bc_ascii_comparison.png")
    img1.save(p_qa1)

    # Sheet 2: Fullwidth punctuation + fullwidth alnum + Kana samples (p1 & p1_g)
    punct_chars = list("，。、：；！？…—―‘’“”（）【】《》「」『』～·・×％＆．＋－／０１２３４５６７８９ＡＢＧＫＬＮＯＰＲＴＺｃｅｋｍｔｘンあいうアイウⅠⅡⅢ←↑→△○♪")
    cols2 = 24
    r2 = (len(punct_chars) + cols2 - 1) // cols2
    bh2 = r2 * 48 + 30
    img2 = Image.new("RGB", (cols2 * 48 + 16, bh2 * 2 + 16), (18, 20, 26))
    dr2 = ImageDraw.Draw(img2)
    for s_idx, (title, pf) in enumerate([("REBUILT p1.fnt MBC Punctuation / Fullwidth / Kana / Symbols", new_p1),
                                         ("REBUILT p1_g.fnt MBC Punctuation / Fullwidth / Kana / Symbols", new_g)]):
        yt = 8 + s_idx * bh2
        dr2.text((8, yt), title, fill=(255, 220, 120), font=lbl)
        for i, ch in enumerate(punct_chars):
            cx = 8 + (i % cols2) * 48
            cy = yt + 24 + (i // cols2) * 48
            c = ch2code.get(ch)
            if c and c in pf["mbc_glyphs"]:
                g, _ = decode_glyph(pf["data"], pf["mbc_glyphs"][c])
                img2.paste(g.convert("RGB"), (cx, cy))
            dr2.rectangle([cx, cy, cx + 47, cy + 47], outline=(40, 45, 55))
    p_qa2 = os.path.join(QA_DIR, "qa_mbc_punct_and_fullwidth.png")
    img2.save(p_qa2)

    # Sheet 3: 160 newly added & high-frequency Hanzi grid (p1 & p1_g)
    new_audit = json.load(open(r"e:\Gemini\trustybell_analysis\work\new_font_audit\new_corpus_charset_audit.json", encoding="utf-8"))
    hanzi_sample = list("信赖铃音肖邦之梦波尔卡阿雷格雷托毕特雪绒花雷特罗行板柔板强音巴洛克华尔兹革命夜曲雨滴") + new_audit["new_non_ascii_missing_from_mod_and_jp"][:120]
    cols3 = 20
    r3 = (len(hanzi_sample) + cols3 - 1) // cols3
    bh3 = r3 * 48 + 30
    img3 = Image.new("RGB", (cols3 * 48 + 16, bh3 * 2 + 16), (18, 20, 26))
    dr3 = ImageDraw.Draw(img3)
    for s_idx, (title, pf) in enumerate([("REBUILT p1.fnt Hanzi (Core + Newly Added 120 Hanzi missing from 1.39 mod)", new_p1),
                                         ("REBUILT p1_g.fnt Hanzi (Core + Newly Added 120 Hanzi missing from 1.39 mod)", new_g)]):
        yt = 8 + s_idx * bh3
        dr3.text((8, yt), title, fill=(255, 220, 120), font=lbl)
        for i, ch in enumerate(hanzi_sample):
            cx = 8 + (i % cols3) * 48
            cy = yt + 24 + (i // cols3) * 48
            c = ch2code.get(ch)
            if c and c in pf["mbc_glyphs"]:
                g, _ = decode_glyph(pf["data"], pf["mbc_glyphs"][c])
                img3.paste(g.convert("RGB"), (cx, cy))
            dr3.rectangle([cx, cy, cx + 47, cy + 47], outline=(35, 40, 50))
    p_qa3 = os.path.join(QA_DIR, "qa_mbc_hanzi_samples.png")
    img3.save(p_qa3)

    # Sheet 4: Simulated in-game dialogue & UI sentences rendered directly from rebuilt binary .fnt!
    lines = [
        "这附近出现的动物不算太强，不过，还是再复习一次战斗方式吧？",
        "Next显示出现时，按住LB/RB就能逃跑——千万别松手！",
        "啊！　最后带了『ン』——！姐姐输了——！",
        "柔板湿原・西侧  HP 1280/1500  MP 340  ATK+15%  (Lv.24)",
        "「肖邦之梦」：雨滴前奏曲、革命练习曲……光与暗的协奏曲！",
        "《信赖铃音》——强音城・华尔兹伯爵【最终乐章】",
    ]
    W4 = 1520
    H4 = (len(lines) * 58 + 36) * 2 + 24
    img4 = Image.new("RGB", (W4, H4), (16, 18, 28))
    dr4 = ImageDraw.Draw(img4)
    for s_idx, (title, pf) in enumerate([("SIMULATED IN-GAME RENDER — REBUILT p1.fnt (Dialogue / Message)", new_p1),
                                         ("SIMULATED IN-GAME RENDER — REBUILT p1_g.fnt (UI / Gothic)", new_g)]):
        yt = 12 + s_idx * (len(lines) * 58 + 36)
        dr4.text((16, yt), title, fill=(255, 220, 120), font=lbl)
        for li, text in enumerate(lines):
            cur_x = 16
            cy = yt + 28 + li * 56
            for ch in text:
                o = ord(ch)
                if o == 0x20:
                    cur_x += 22
                    continue
                if o < 0x80:
                    g, (gx, gy, gw, gh, _) = decode_glyph(pf["data"], pf["bc_glyphs"][o])
                    # Composite glyph with proportional-ish halfwidth advance (~28px for p1, ~32px for p1_g)
                    adv = max(24, gw + 6) if s_idx == 0 else max(28, gw + 6)
                    # Shift cropped glyph horizontally to cur_x
                    crop = g.crop((gx, 0, gx + gw, 48))
                    # Alpha-blend white text onto dark blue RPG textbox background
                    fg = Image.new("RGB", crop.size, (245, 248, 255))
                    img4.paste(fg, (cur_x + (adv - gw) // 2, cy), crop)
                    cur_x += adv
                else:
                    c = ch2code[ch]
                    g, _ = decode_glyph(pf["data"], pf["mbc_glyphs"][c])
                    fg = Image.new("RGB", (48, 48), (245, 248, 255))
                    img4.paste(fg, (cur_x, cy), g)
                    cur_x += 48
    p_qa4 = os.path.join(QA_DIR, "qa_simulated_ingame_dialogue.png")
    img4.save(p_qa4)
    return [p_qa1, p_qa2, p_qa3, p_qa4]


def main():
    charmap = json.load(open(CHARMAP_JSON, encoding="utf-8"))
    out_p1 = os.path.join(OUT_DIR, "p1.fnt")
    out_g = os.path.join(OUT_DIR, "p1_g.fnt")

    print("Building p1.fnt (LXGW WenKai Medium)...")
    res_p1 = build_one_font(
        label="p1.fnt", jp_path=JP_P1, ttf_path=WENKAI_MED, variation=None,
        mbc_px=44, mbc_baseline=40, bc_px=46, bc_baseline=41,
        charmap=charmap, out_path=out_p1,
    )
    print(f"  p1.fnt built: {res_p1['rebuilt_bytes']} B (JP orig {res_p1['jp_original_bytes']} B, delta={res_p1['delta_bytes_vs_jp']:+d} B), metrics={res_p1['metrics_verified']}")

    print("Building p1_g.fnt (Noto Sans SC Bold)...")
    res_g = build_one_font(
        label="p1_g.fnt", jp_path=JP_G, ttf_path=NOTO_VF, variation="Bold",
        mbc_px=41, mbc_baseline=40, bc_px=45, bc_baseline=42,
        charmap=charmap, out_path=out_g,
    )
    print(f"  p1_g.fnt built: {res_g['rebuilt_bytes']} B (JP orig {res_g['jp_original_bytes']} B, delta={res_g['delta_bytes_vs_jp']:+d} B), metrics={res_g['metrics_verified']}")

    print("Verifying 100% corpus coverage across all 16,744 records...")
    cov = verify_100pct_corpus_coverage(out_p1, out_g, charmap)
    print(f"  Coverage PASS: {cov}")

    print("Rendering visual QA contact sheets...")
    qa_paths = render_qa_sheets(out_p1, out_g, charmap)
    for qp in qa_paths:
        print(f"  Saved {qp}")

    manifest = {
        "charmap_path": CHARMAP_JSON,
        "p1_fnt": res_p1,
        "p1_g_fnt": res_g,
        "combined_decoded_bytes": res_p1["rebuilt_bytes"] + res_g["rebuilt_bytes"],
        "jp_combined_decoded_bytes": res_p1["jp_original_bytes"] + res_g["jp_original_bytes"],
        "combined_delta_vs_jp_bytes": (res_p1["rebuilt_bytes"] + res_g["rebuilt_bytes"]) - (res_p1["jp_original_bytes"] + res_g["jp_original_bytes"]),
        "corpus_coverage": cov,
        "qa_sheets": qa_paths,
    }
    os.makedirs(os.path.dirname(MANIFEST_JSON), exist_ok=True)
    with open(MANIFEST_JSON, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print(f"Saved {MANIFEST_JSON}")


if __name__ == "__main__":
    main()
