"""Strict BTX parser and structural validator for Eternal Sonata / Trusty Bell.

Fixes shortcomings of naive scan:
- Validates BTX total boundaries, language count, sub-block bounds, entry table bounds.
- Rejects duplicate string IDs within a language sub-block.
- Bounds NUL-terminated string search strictly to the owning language sub-block's legal end
  (never scanning into subsequent language blocks or past BTX end).
- Records every rejected candidate 'BTX ' magic offset with its explicit failure reason
  (e.g., default.xex @0x72424 printf format string) instead of silently swallowing.
- Exposes exact sub-block geometry (start, etab, nxt, field_0c, count, str_pool_start, legal_end, avail_bytes)
  for true byte-budget capacity auditing.
"""
import struct

LANGS = ["JPN ", "USA ", "GBR ", "FRA ", "ITA ", "DEU ", "ESP "]


class BadBTX(Exception):
    pass


def _u32(data: bytes, off: int) -> int:
    if off < 0 or off + 4 > len(data):
        raise BadBTX(f"read past end at 0x{off:x}")
    return struct.unpack_from(">I", data, off)[0]


def parse_btx_strict(data: bytes, base: int) -> dict:
    if data[base:base + 4] != b"BTX ":
        raise BadBTX(f"no magic at 0x{base:x}")
    first = _u32(data, base + 4)
    size = _u32(data, base + 8)
    nlangs = _u32(data, base + 0x0C)
    if first < 0x10 or first >= size:
        raise BadBTX(f"invalid first sub-block offset 0x{first:x} (blob size 0x{size:x})")
    if not (0 < nlangs <= 16):
        raise BadBTX(f"implausible language count {nlangs}")
    if not (0x10 < size <= len(data) - base):
        raise BadBTX(f"implausible blob size 0x{size:x}")

    blob_end = base + size
    q = base + first
    subblocks = {}
    lang_order = []

    for idx in range(nlangs):
        if q + 0x14 > blob_end:
            raise BadBTX(f"sub-block {idx} header escapes blob at 0x{q:x}")
        lang = data[q:q + 4].decode("ascii", "replace")
        if lang not in LANGS:
            raise BadBTX(f"unknown language fourcc {lang!r} at 0x{q:x}")
        if lang in subblocks:
            raise BadBTX(f"duplicate language sub-block {lang!r} at 0x{q:x}")
        etab = _u32(data, q + 4)
        nxt = _u32(data, q + 8)
        field_0c = _u32(data, q + 0x0C)
        count = _u32(data, q + 0x10)
        if etab < 0x14:
            raise BadBTX(f"invalid etab offset 0x{etab:x} in {lang!r}")
        if not (0 <= count <= 0x10000):
            raise BadBTX(f"implausible entry count {count} in {lang!r}")
        etab_start = q + etab
        str_pool_start = etab_start + 8 * count
        if str_pool_start > blob_end:
            raise BadBTX(f"entry table escapes blob in {lang!r} at 0x{q:x}")

        # Determine exact legal end of this language sub-block!
        is_last = (idx == nlangs - 1)
        if not is_last:
            if nxt == 0:
                raise BadBTX(f"non-final sub-block {lang!r} has next=0 at 0x{q:x}")
            sub_end = q + nxt
            if sub_end > blob_end or sub_end < str_pool_start:
                raise BadBTX(f"non-final sub-block {lang!r} next=0x{nxt:x} invalid at 0x{q:x}")
        else:
            # Final sub-block: if nxt > 0 and q + nxt <= blob_end, use q + nxt (preserving unknown tail if any);
            # if nxt == 0 or points past blob_end (common shipped shape), bound at blob_end!
            if nxt > 0 and (q + nxt) <= blob_end:
                sub_end = q + nxt
            else:
                sub_end = blob_end
            if sub_end < str_pool_start:
                raise BadBTX(f"final sub-block {lang!r} end precedes entry table at 0x{q:x}")

        entries = {}
        max_str_end = str_pool_start
        for i in range(count):
            e = etab_start + 8 * i
            sid = _u32(data, e)
            soff = _u32(data, e + 4)
            if sid in entries:
                raise BadBTX(f"duplicate string id {sid} in {lang!r} at 0x{q:x}")
            start = q + soff
            if not (str_pool_start <= start < sub_end):
                raise BadBTX(f"string id {sid} offset 0x{soff:x} outside sub-block pool [{str_pool_start:#x}, {sub_end:#x}) in {lang!r}")
            stop = data.find(b"\x00", start, sub_end)
            if stop < 0:
                raise BadBTX(f"unterminated string id {sid} in {lang!r} within sub-block end 0x{sub_end:x}")
            entries[sid] = data[start:stop]
            if stop + 1 > max_str_end:
                max_str_end = stop + 1

        subblocks[lang] = {
            "q": q,
            "etab": etab,
            "nxt": nxt,
            "field_0c": field_0c,
            "count": count,
            "str_pool_start": str_pool_start,
            "sub_end": sub_end,
            "avail_pool_bytes": sub_end - str_pool_start,
            "actual_used_span": max_str_end - str_pool_start,
            "unknown_tail_bytes": (blob_end - sub_end) if is_last else 0,
            "is_last": is_last,
            "entries": entries,
        }
        lang_order.append(lang)
        q += nxt

    return {
        "offset": base,
        "size": size,
        "first": first,
        "nlangs": nlangs,
        "lang_order": lang_order,
        "subblocks": subblocks,
    }


def scan_btx_strict(data: bytes):
    """Return (valid_blobs, rejected_candidates)."""
    valid = []
    rejected = []
    pos = data.find(b"BTX ")
    while pos >= 0:
        try:
            blob = parse_btx_strict(data, pos)
            valid.append(blob)
            pos = data.find(b"BTX ", pos + blob["size"])
        except (BadBTX, struct.error) as ex:
            rejected.append({"offset": pos, "offset_hex": hex(pos), "reason": str(ex)})
            pos = data.find(b"BTX ", pos + 4)
    return valid, rejected
