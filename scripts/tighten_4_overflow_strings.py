"""Tighten the exact 4 Mode A overflowing short-string patterns in trustybell_translation_pack_edit/chunks/*.txt:
1. '<g>将%s递了过去。<w>' (56 .e files, 20B -> 18B) -> '<g>递出了%s。<w>'
2. '<g>把%s交了出去。<w>' (10 .e files, 20B -> 18B) -> '<g>交出了%s。<w>'
3. '<d48><v1><u><g>吉尔……<w1500>' (1 .e file, 30B -> 28B) -> '<d48><v1><u><g>吉尔…<w1500>'
4. cfdata/fmt09.e#0 id=4: '刚才一瞬好像往下沉了一点……。' -> '刚才好像沉了一下……。' (saves 8B, gives +4B margin)
Only modifies exact matching 新校对： lines whose stable_id belongs to the 68 overflowing Mode A blobs!
"""
import json
import os
import re

CHUNKS_DIR = r"e:\Gemini\trustybell_translation_pack_edit\chunks"
AUDIT_JSON = r"e:\Gemini\trustybell_analysis\output\porting_audit\new_text_btx_capacity_manifest.json"


def main():
    au = json.load(open(AUDIT_JSON, encoding="utf-8"))
    ov_blobs = {(x["file"], x["blob"]) for x in au["modeA_strict_jpn_inplace"]["e_overflows"]}
    assert len(ov_blobs) == 68, f"Expected 68 overflow blobs, got {len(ov_blobs)}"

    replacements = {
        "<g>将%s递了过去。<w>": "<g>递出了%s。<w>",
        "<g>把%s交了出去。<w>": "<g>交出了%s。<w>",
        "<d48><v1><u><g>吉尔……<w1500>": "<d48><v1><u><g>吉尔…<w1500>",
    }

    id_re = re.compile(r"^\[([^\]]+)\]")
    changed_count = 0
    changed_by_rule = {}
    files_modified = 0

    for fn in sorted(os.listdir(CHUNKS_DIR)):
        if not fn.endswith(".txt"):
            continue
        fpath = os.path.join(CHUNKS_DIR, fn)
        lines = open(fpath, encoding="utf-8").read().splitlines(keepends=True)
        cur_blob = None
        cur_sid = None
        file_dirty = False
        new_lines = []
        for ln in lines:
            m = id_re.match(ln)
            if m:
                sid = m.group(1)
                cur_sid = sid
                if "#text:" in sid:
                    fpart, rest = sid.split("#text:", 1)
                    bpart, _lang, _id = rest.split("/", 2)
                    cur_blob = (fpart.lower().replace("\\", "/"), int(bpart))
                else:
                    cur_blob = None
            elif ln.startswith("新校对：") and cur_blob in ov_blobs:
                val = ln[len("新校对："):].rstrip("\r\n")
                eol = ln[len(ln.rstrip("\r\n")):]
                new_val = None
                if val in replacements:
                    new_val = replacements[val]
                    changed_by_rule[val] = changed_by_rule.get(val, 0) + 1
                elif cur_sid == "cfdata/fmt09.e#text:0/JPN/4" and "刚才一瞬好像往下沉了一点……。" in val:
                    new_val = val.replace("刚才一瞬好像往下沉了一点……。", "刚才好像沉了一下……。")
                    changed_by_rule["fmt09.e#0/4"] = changed_by_rule.get("fmt09.e#0/4", 0) + 1
                if new_val is not None:
                    ln = "新校对：" + new_val + eol
                    file_dirty = True
                    changed_count += 1
            new_lines.append(ln)
        if file_dirty:
            with open(fpath, "w", encoding="utf-8", newline="") as f:
                f.writelines(new_lines)
            files_modified += 1

    print(f"Updated {changed_count} entries across {files_modified} chunk files:")
    for k, v in changed_by_rule.items():
        print(f"  {v:3d}x : {k}")
    assert changed_count == 68, f"Expected 68 updated entries, got {changed_count}"


if __name__ == "__main__":
    main()
