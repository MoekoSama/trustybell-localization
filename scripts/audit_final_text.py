"""Collect editorial warnings separately from structural release checks."""
import json
import re
import sys
from collections import Counter
from release_checks import ROOT, AUDIT, PROOF, RELEASE, digest, load, read, require

sys.path.insert(0, str(PROOF.parent))
import check_and_export_proofread as pack


def main():
    manifest, baseline = pack.build_baseline_chunk_map()
    rules = pack.load_glossary()
    metadata = {r['stable_id']: r for r in map(json.loads, read(pack.BASELINE_JSONL).splitlines())}
    notes = []
    exported = []
    for chunk in manifest['chunks']:
        path = PROOF.parent / chunk['chunk_file']
        errors, warnings, rows, _ = pack.check_chunk_against_baseline(str(path), baseline, metadata, rules)
        require(not errors, str(errors[:3]))
        exported.extend(rows)
        for message in warnings:
            kind = next(k for k in ('exact copy', 'lacks canonical term', 'AI-slop', 'pseudo-archaic') if k in message)
            notes.append({'category': kind, 'message': message})
    require(exported == load(PROOF)['entries'], 'Chunk export is stale')
    source = {f"{r['file']}#text:{r['blob']}/JPN/{r['id']}": r['jp_text']
              for r in load(ROOT / 'work/jp_text_all.json')['records']}
    revisions = []
    for row in exported:
        sid = row['stable_id']
        old = row['new_proofread']
        new = old.replace('克雷申多', '克雷仙多').replace('索尔费吉', '索尔费日')
        if sid == 'cfdata/e4090.e#text:0/JPN/9':
            new = new.replace('流行供人起舞的圆舞曲', '人们热衷于跳华尔兹').replace('并不太受接受', '却不大受欢迎')
        if sid.startswith(('cfdata/rtd01.e#', 'cfdata/rtd44.e#')) and r'<w>\n' not in source[sid]:
            new = new.replace(r'<w>\n', r'\n')
        if sid == 'cfdata/zzz01.e#text:1/JPN/3448':
            new = new.replace(r'笑……。\n所谓', '笑……。<w>所谓')
        if old != new:
            revisions.append(dict(stable_id=sid, before=old, after=new))
            row['new_proofread'] = new
    RELEASE.write_text(json.dumps({'entries': exported}, ensure_ascii=False, indent=2), encoding='utf8')
    differences = []
    for row in exported:
        sid = row['stable_id']
        jp, cn = source[sid], row['new_proofread']
        if re.findall(r'<[^>]+>|\\n', jp) != re.findall(r'<[^>]+>|\\n', cn):
            kind = next((t for t in ('<p>', '<w>', '<g>') if jp.count(t) != cn.count(t)), 'line_break')
            differences.append(dict(stable_id=sid, category=kind, jp=jp, translation=cn))
    result = {'source_sha256': digest(PROOF.read_bytes()), 'release_sha256': digest(RELEASE.read_bytes()),
              'revisions': revisions, 'warnings': dict(Counter(n['category'] for n in notes)),
              'control_counts': dict(Counter(d['category'] for d in differences)),
              'control_differences': differences, 'editorial_notes': notes}
    print(result['warnings'], result['control_counts'])
    (AUDIT / 'text_review.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf8')


if __name__ == '__main__':
    main()
