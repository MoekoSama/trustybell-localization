"""Shared checks for the release corpus and non-BTX font dependencies."""
import hashlib
import json
import re
from pathlib import Path
from btx_strict import scan_btx_strict

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / 'output/porting_audit'
FONT = ROOT / 'output/font_rebuild'
UNPACKED = ROOT / 'work/jp_unpacked'
XEX = ROOT / 'work/default_jp_unpacked.xex'
PROOF = ROOT.parent / 'trustybell_translation_pack_edit/exported_human_proofread.json'


RELEASE = AUDIT / 'release_proofread.json'


def read(path):
    return Path(path).read_text(encoding='utf-8-sig')


def load(path):
    return json.loads(read(path))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def key(r):
    return r['file'], r['blob'], r['id']


def checked_text(records, entries):
    source = {key(r): bytes.fromhex(r['jp_hex']) for r in records}
    require(len(source) == len(records) == 16744, 'Invalid source keys')
    result = {}
    for item in entries:
        sid = item['stable_id']
        match = re.fullmatch(r'(.+)#text:(\d+)/JPN/(\d+)', sid)
        require(match, sid)
        f, blob, num = match.groups()
        k = f, int(blob), int(num)
        require(k in source and k not in result and source[k], sid)
        require(item.get('jp_raw_sha256') == digest(source[k]), 'Source mismatch: ' + sid)
        text = item['new_proofread']
        require(isinstance(text, str) and text.strip() and not re.search(r'[\x00-\x1f]', text), sid)
        jp = source[k].decode('cp932')
        pattern = r'<(?![wpg]>)[^>]+>|%[-+#0-9.*]*[a-zA-Z]'
        require(re.findall(pattern, jp) == re.findall(pattern, text), 'Control mismatch: ' + sid)
        result[k] = text
    require(len(result) == 15073, 'Unexpected translation count')
    return result


def external_strings():
    data = bytearray(XEX.read_bytes())
    blobs, _ = scan_btx_strict(bytes(data))
    require(len(blobs) == 23, 'Unexpected XEX BTX count')
    for blob in blobs:
        start = blob['offset']
        data[start:start + blob['size']] = bytes(blob['size'])
    pattern = rb'(?<=\x00)(?:[\x0a\x0d\x20-\x7e]|[\x81-\x9f\xe0-\xea][\x40-\x7e\x80-\xfc]){3,}\x00'
    rows = []
    for match in re.finditer(pattern, data):
        raw = match.group()[:-1]
        try:
            text = raw.decode('cp932')
        except UnicodeDecodeError:
            continue
        if len(re.findall('[ぁ-んァ-ヶ]', text)) >= 3 and text.encode('cp932') == raw:
            rows.append({'offset': hex(match.start()), 'text': text})
    require(len(rows) == 453, 'Check non-BTX candidate set')
    return rows


def verify_release(tests=False, collect=None):
    import csv
    import struct
    from PIL import Image
    from btx_strict import parse_btx_strict
    from decode_fonts_verified import parse_font
    from build_charmap_and_audit_text import encode_text_to_bytes

    records = load(ROOT / 'work/jp_text_all.json')['records']
    entries = load(RELEASE)['entries']
    require(load(AUDIT / 'text_review.json')['source_sha256'] == digest(PROOF.read_bytes()), 'Refresh final text')
    require(load(AUDIT / 'text_review.json')['release_sha256'] == digest(RELEASE.read_bytes()), 'Release text drift')
    translations = checked_text(records, entries)
    if tests:
        for bad in (entries + entries[:1], entries[:-1],
                    [dict(entries[0], jp_raw_sha256='0' * 64)] + entries[1:]):
            try:
                checked_text(records, bad)
            except ValueError:
                continue
            raise ValueError('Malformed proofread input accepted')

    source = {key(r): bytes.fromhex(r['jp_hex']) for r in records}
    codes = load(FONT / 'new_charmap.json')['code_to_entry']
    mapping = {v['char']: int(k, 16) for k, v in codes.items()}
    require(len(mapping) == len(codes), 'Duplicate glyph')
    candidates = external_strings()
    require(load(AUDIT / 'external_strings.json') == candidates, 'External text drift')
    for row in candidates:
        require(encode_text_to_bytes(row['text'], mapping) == row['text'].encode('cp932'), row['offset'])

    fonts = load(AUDIT / 'font_rebuild_manifest.json')
    require(fonts['text_sha256'] == digest(RELEASE.read_bytes()) and
            fonts['map_sha256'] == digest((FONT / 'new_charmap.json').read_bytes()), 'Rebuild fonts')
    budget = load(AUDIT / 'compression_and_memory_audit.json')
    assets = {'p1.fnt', 'p1_g.fnt'}
    for name in sorted(assets):
        font = parse_font(FONT / name)
        sha = digest(font['data'])
        require(sha == fonts[name.replace('.', '_')]['sha256'], name)
        require(any(b.get('sha256') == sha and b['roundtrip_byte_exact']
                    for b in budget['lzss_roundtrip_benchmarks']), 'Recheck compression: ' + name)
        require(list(font['mbc_codes']) == sorted(mapping.values()) and
                set(font['mbc_glyphs']) == set(mapping.values()), 'Font codes: ' + name)
        require(len(font['data']) <= (UNPACKED / name).stat().st_size, 'Font size: ' + name)

    images = load(AUDIT / 'finished_66_images_writeback_manifest.json')
    table = list(csv.DictReader(read(ROOT / 'output/images/image_text_translation_map.csv').splitlines()))
    paths = {'game_body_jp/' + m['png_rel'] for m in images['entries']}
    require(len(paths) == len(table) == len(images['entries']) == 66 and
            paths == {r['jp_image_path'] for r in table}, 'Image mapping mismatch')
    ranges = {}
    for m in images['entries']:
        rel = m['png_rel']
        original = ROOT / 'output/images/game_body_jp' / rel
        finished = Path(images['source_dir_readonly']) / rel
        require(digest(original.read_bytes()) == m['original_sha256'] and
                digest(finished.read_bytes()) == m['png_sha256'], rel)
        with Image.open(finished) as im:
            im.load()
            require(list(im.size) == m['jp_size'] and im.mode == 'RGBA', rel)
        require(m['changed'] == (m['original_sha256'] != m['png_sha256']), rel)
        if m['changed']:
            assets.add(m['container'])
        pos = int(m['jp_pix_abs_hex'], 16)
        with (UNPACKED / m['container']).open('rb') as fp:
            fp.seek(pos - 128)
            header = fp.read(128)
        require(header[:4] == b'DDS ' and header[84:88] == b'DXT5', rel)
        height, width = struct.unpack_from('<II', header, 12)
        levels = struct.unpack_from('<I', header, 28)[0]
        require([width, height] == m['jp_size'] and levels == max(width, height).bit_length(), rel)
        size = sum(((max(1, width >> i)+3)//4) * ((max(1, height >> i)+3)//4) * 16
                   for i in range(levels))
        require(size == m['jp_pix_size'], rel)
        ranges.setdefault(m['container'], []).append((pos, pos + size))

    blocks = load(AUDIT / 'new_text_btx_capacity_manifest.json')['per_blob']
    require(len(blocks) == 761, 'BTX count')
    for b in blocks:
        f, offset = b['file'], int(b['btx_offset_hex'], 16)
        with (XEX if f == 'default.xex' else UNPACKED / f).open('rb') as fp:
            fp.seek(offset)
            buf = bytearray(fp.read(b['btx_total_bytes']))
        ranges.setdefault(f, []).append((offset, offset + len(buf)))
        before = parse_btx_strict(bytes(buf), 0)['subblocks']
        j = before['JPN ']
        q = j['q']
        pool = bytearray()
        locations = {}
        expected = {}
        for i, (num, raw) in enumerate(j['entries'].items()):
            k = f, b['blob'], num
            require(source.pop(k) == raw, str(k))
            value = encode_text_to_bytes(translations[k], mapping) if k in translations else raw
            expected[num] = value
            if value not in locations:
                locations[value] = j['str_pool_start'] - q + len(pool)
                pool.extend(value + b'\0')
            struct.pack_into('>I', buf, q + j['etab'] + 8*i + 4, locations[value])
        require(len(pool) == b['new_need_bytes'] <= j['avail_pool_bytes'] and
                b['modeA_margin_bytes'] == j['avail_pool_bytes'] - len(pool), f)
        require(b['changed'] == (expected != j['entries']), f)
        if b['changed'] and f != 'default.xex':
            assets.add(f)
        start = j['str_pool_start']
        buf[start:start + len(pool)] = pool
        if collect is not None and b['changed']:
            collect(f, offset + q + j['etab'], bytes(buf[q + j['etab']:start + len(pool)]))
        after = parse_btx_strict(bytes(buf), 0)['subblocks']
        require(after.pop('JPN ')['entries'] == expected, f)
        before.pop('JPN ')
        require(before == after, f)
    for name, spans in ranges.items():
        spans.sort()
        require(all(a[1] <= b[0] for a, b in zip(spans, spans[1:])), name)
    require(not source and sorted(assets) == budget['assets_to_pack'], 'Asset scope mismatch')
    print(f'[PASS] Release inputs, 761 BTX round trips, 453 external strings, 66 images, {len(assets)} assets')
