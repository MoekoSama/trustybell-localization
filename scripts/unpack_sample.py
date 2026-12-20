import os
import struct
import sys

sys.path.insert(0, r"e:\Gemini\trustybell_analysis\refs")
from scripts_unpack_e import load_toc, unpack_file

GAME = r"d:\Trusty Bell - Chopin no Yume (Japan)"
WORK = r"e:\Gemini\trustybell_analysis\work"
os.makedirs(os.path.join(WORK, "jp_unpacked"), exist_ok=True)

toc = load_toc(GAME)
print(f"Loaded index.vmtoc: {len(toc)} entries")

for rel in ["p1.fnt", "p1_g.fnt", "title.bmd"]:
    out, expected, flag = unpack_file(rel, root=GAME, toc=toc)
    dst = os.path.join(WORK, "jp_unpacked", rel)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst, "wb") as f:
        f.write(out)
    print(f"Unpacked {rel}: flag={flag} expected={expected} got={len(out)} head={out[:28].hex(' ')}")
