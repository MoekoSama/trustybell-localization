"""Inspect exact PS3 EBOOT.elf save-hint float table (around 0x467b00..0x467c94) and the 9 JPN menu header top-bar entries
so we can safely apply v1.0.4c-grade anti-clipping spacing adjustments to PS3 EBOOT.elf."""
import struct

ELF_PATH = r"e:\Gemini\trustybell_analysis\work\ps3_audit\EBOOT.elf"
elf = open(ELF_PATH, "rb").read()

print("=== 1. SAVE-HINT FLOAT TABLE AT 4-BYTE ALIGNMENT BEFORE 0x467c94 ===")
# Earlier we saw 0x467c24 had [615.0, 23.0, 515.0, 23.0, 675.0, 23.0, 475.0, 43.0, ...]
for off in range(0x467a84, 0x467c94, 8):
    x, y = struct.unpack_from(">ff", elf, off)
    if 0.0 <= y <= 100.0 and 0.0 <= x <= 1280.0:
        print(f"  @ {hex(off)}: x={x:6.1f} y={y:5.1f}")

print("\n=== 2. INSPECT ALL 9 JPN MENU HEADER TOP-BAR ITEMS ===")
hdrs = [
    (0x44ffac, "main"), (0x4507c0, "items"), (0x451284, "status"),
    (0x452050, "party"), (0x4529a4, "settings"), (0x453850, "shop"),
    (0x45490c, "piano"), (0x454e6c, "music"), (0x455274, "photo_costume"),
]
sizes = {3000: 2, 3100: 2, 707: 3, 700: 7, 100: 7, 130: 7, 200: 10}
for start, name in hdrs:
    p = start + 28
    items = []
    for _ in range(40):
        kind, ident = struct.unpack_from(">2i", elf, p)
        if kind == 3100 and ident == 0:
            break
        if kind not in sizes:
            items.append(("STOP_UNK", hex(p), kind, ident))
            break
        if kind in (100, 130, 200, 700):
            x, y = struct.unpack_from(">2i", elf, p + 8)
            items.append((hex(p), kind, ident, x, y))
        p += 4 * sizes[kind]
    print(f"  [{name:13s} @ {hex(start)}] top items ({len(items)}):")
    for it in items:
        print(f"    {it}")
