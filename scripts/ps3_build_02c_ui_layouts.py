"""Inspect PS3 EBOOT.elf JPN menu layouts (0x44e000..0x456000) & save-hint coordinates (around 0x467b00..0x467d00)
to verify ALL UI boxes/widths/X-positions so zero Chinese labels clip or overflow the screen."""
import struct

ELF_PATH = r"e:\Gemini\trustybell_analysis\work\ps3_audit\EBOOT.elf"
elf = open(ELF_PATH, "rb").read()

# 1. Inspect ALL (kind=200, id, x, y, w, h, ...) rows in JPN menu layout range 0x44f000..0x456000!
print("=== 1. JPN MENU LAYOUT (200, id, x, y, w, h, ?, font, ?, ?) IN 0x44f000..0x456000 ===")
# Also check header markers (100, ..., -370, -15, 1000, 1000, -1)
pat_tail = struct.pack(">5i", -370, -15, 1000, 1000, -1)
p = 0x44e000
hdrs = []
while p < 0x456000:
    i = elf.find(pat_tail, p, 0x456000)
    if i < 0:
        break
    hdr = struct.unpack_from(">7i", elf, i - 8)
    hdrs.append((hex(i - 8), hdr))
    p = i + 4
print(f"JPN menu header blocks (-370,-15,1000,1000,-1) in 0x44e000..0x456000: {len(hdrs)}")
for h_off, hdr in hdrs:
    print(f"  HEADER @ {h_off}: {hdr}")

# Print ALL (kind=200, id, x, y, w, h, a, font, b, c) in 0x44f000..0x456000 with tight width (w <= 120) or right-edge hint (y <= 47 and x >= 500)
tight_rows = []
right_hints = []
for off in range(0x44f000, 0x456000, 4):
    kind, bid = struct.unpack_from(">2i", elf, off)
    if kind == 200 and 0 <= bid < 225:
        r = struct.unpack_from(">10i", elf, off)
        x, y, w, h, f0, fsz, m1, one = r[2:]
        if m1 == -1 and one in (0, 1, 2) and 16 <= fsz <= 64 and 0 <= h <= 200 and 0 < w <= 1200:
            if w <= 120 and bid in (51, 52, 53, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71, 73, 74, 75, 76, 77, 78, 79, 80, 215, 217, 218, 220, 221):
                tight_rows.append((hex(off), r))
            if 0 <= y <= 47 and x >= 500:
                right_hints.append((hex(off), r))

print(f"\nTight-width (w<=120) JPN menu rows in 0x44f000..0x456000: {len(tight_rows)}")
for o, r in tight_rows:
    print(f"  @ {o}: id={r[1]:3d} x={r[2]:4d} y={r[3]:3d} w={r[4]:3d} h={r[5]:2d} font={r[7]:2d} | {r}")

print(f"\nRight-edge top-bar hints (y<=47, x>=500) in 0x44f000..0x456000: {len(right_hints)}")
for o, r in right_hints:
    print(f"  @ {o}: id={r[1]:3d} x={r[2]:4d} y={r[3]:3d} w={r[4]:3d} h={r[5]:2d} font={r[7]:2d}")

# 2. Check save hints right BEFORE 0x467c94 (0x467900..0x467c94)!
print("\n=== 2. SAVE HINTS FLOATS IN 0x467800..0x467c94 ===")
pairs = []
for off in range(0x467800, 0x467c94, 8):
    x, y = struct.unpack_from(">ff", elf, off)
    if y in (23.0, 43.0) and 16.0 < x < 1000.0:
        pairs.append((hex(off), x, y))
print(f"Found {len(pairs)} (x, 23/43) pairs in 0x467800..0x467c94:")
for p0 in pairs[:12]:
    print(f"  {p0}")
if len(pairs) > 12:
    print(f"  ... last 6: {pairs[-6:]}")
