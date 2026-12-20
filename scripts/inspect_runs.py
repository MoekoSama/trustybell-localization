import json

data = json.load(open(r"e:\Gemini\trustybell_analysis\work\charmap\recovered_charmap_raw.json", encoding="utf-8"))
print(f"Total entries: {len(data)}")

# Find major breaks in ord(char) where ord drops by > 200
breaks = [0]
for i in range(1, len(data)):
    # Use smoothed check: if ord drops significantly compared to median of previous 3
    prev_med = sorted([data[max(0, i-3)]["ord"], data[max(0, i-2)]["ord"], data[i-1]["ord"]])[1]
    next_med = sorted([data[i]["ord"], data[min(len(data)-1, i+1)]["ord"], data[min(len(data)-1, i+2)]["ord"]])[1]
    if next_med < prev_med - 500 and (i - breaks[-1]) > 5:
        breaks.append(i)
breaks.append(len(data))

print("Detected major Unicode runs:")
for b0, b1 in zip(breaks[:-1], breaks[1:]):
    seg = data[b0:b1]
    sample_head = "".join(r["char"] for r in seg[:15])
    sample_tail = "".join(r["char"] for r in seg[-15:])
    print(f"  [{b0:4d}..{b1-1:4d}] len={b1-b0:4d} sjis={seg[0]['code_hex']}..{seg[-1]['code_hex']} | head={sample_head} | tail={sample_tail}")

# Also print exact boundaries around any codepoint jump!
print("\nDetailed transition inspection around each break:")
for b in breaks[1:-1]:
    print(f"--- Break at idx {b} ---")
    for k in range(max(0, b-5), min(len(data), b+6)):
        r = data[k]
        print(f"  [{k:4d}] {r['code_hex']} -> {r['char']} (U+{r['ord']:04X}) sc={r['score']} top3={r['top5'][:3]}")
