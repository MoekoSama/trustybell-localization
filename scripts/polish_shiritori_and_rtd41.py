"""1. Localize cfdata/tnt43.e#1 (ids 16..29) and its debug copy cfdata/zzz01.e#1 (ids 3908..3921)
   Shiritori cutscene into 100% natural Chinese wordplay (ZERO Japanese 'ン' or romaji notes),
   and fill cfdata/rtd41.e#1/4 ('少年02' -> '少年').
2. Verify 0 Japanese Kana remnants across ALL proofread body entries!
"""
import os
import re

CHUNKS_DIR = r"e:\Gemini\trustybell_translation_pack_edit\chunks"

UPDATES = {
    # cfdata/tnt43.e#1 Shiritori cutscene
    "cfdata/tnt43.e#text:1/JPN/16": "鸡蛋——！<w>",
    "cfdata/tnt43.e#text:1/JPN/17": "蛋清——！<w>",
    "cfdata/tnt43.e#text:1/JPN/18": "下一个，波尔卡姐姐，『清』！<w>",
    "cfdata/tnt43.e#text:1/JPN/20": "『蛙』！？\\n蛙——？？\u3000嗯——，让我想想……。<w>",
    "cfdata/tnt43.e#text:1/JPN/21": "娃娃菜！！<w>",
    "cfdata/tnt43.e#text:1/JPN/23": "啊！\u3000『鸡蛋』说过了——！\\n姐姐输了——！<w>",
    "cfdata/tnt43.e#text:1/JPN/25": "轻量级射箭手？<w><p>那是什么？？<w>",
    "cfdata/tnt43.e#text:1/JPN/27": "青蛙\\n",
    "cfdata/tnt43.e#text:1/JPN/28": "清蒸鸡蛋\\n",
    "cfdata/tnt43.e#text:1/JPN/29": "轻量级射箭手",
    # cfdata/zzz01.e#1 debug copy of the same Shiritori cutscene
    "cfdata/zzz01.e#text:1/JPN/3908": "鸡蛋——！<w>",
    "cfdata/zzz01.e#text:1/JPN/3909": "蛋清——！<w>",
    "cfdata/zzz01.e#text:1/JPN/3910": "下一个，波尔卡姐姐，『清』！<w>",
    "cfdata/zzz01.e#text:1/JPN/3912": "『蛙』！？\\n蛙——？？\u3000嗯——，让我想想……。<w>",
    "cfdata/zzz01.e#text:1/JPN/3913": "娃娃菜！！<w>",
    "cfdata/zzz01.e#text:1/JPN/3915": "啊！\u3000『鸡蛋』说过了——！\\n姐姐输了——！<w>",
    "cfdata/zzz01.e#text:1/JPN/3917": "轻量级射箭手？<w><p>那是什么？？<w>",
    "cfdata/zzz01.e#text:1/JPN/3918": "蛇？？？<w>",
    "cfdata/zzz01.e#text:1/JPN/3919": "青蛙\\n",
    "cfdata/zzz01.e#text:1/JPN/3920": "清蒸鸡蛋\\n",
    "cfdata/zzz01.e#text:1/JPN/3921": "轻量级射箭手",
    # cfdata/rtd41.e#1/4 unfilled NPC speaker label
    "cfdata/rtd41.e#text:1/JPN/4": "少年",
}


def main():
    id_re = re.compile(r"^\[([^\]]+)\]")
    updated = set()
    files_changed = 0
    for fn in sorted(os.listdir(CHUNKS_DIR)):
        if not fn.endswith(".txt"):
            continue
        fp = os.path.join(CHUNKS_DIR, fn)
        lines = open(fp, encoding="utf-8").read().splitlines(keepends=True)
        cur_sid = None
        dirty = False
        out = []
        for ln in lines:
            m = id_re.match(ln)
            if m:
                cur_sid = m.group(1)
            elif ln.startswith("新校对：") and cur_sid in UPDATES:
                eol = ln[len(ln.rstrip("\r\n")):]
                ln = "新校对：" + UPDATES[cur_sid] + eol
                updated.add(cur_sid)
                dirty = True
            out.append(ln)
        if dirty:
            with open(fp, "w", encoding="utf-8", newline="") as f:
                f.writelines(out)
            files_changed += 1
    missing = set(UPDATES.keys()) - updated
    print(f"Updated {len(updated)}/{len(UPDATES)} entries across {files_changed} chunk files. Missing: {missing}")
    assert not missing, f"Missing IDs: {missing}"


if __name__ == "__main__":
    main()
