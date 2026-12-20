"""DEPRECATED one-off charmap revision script (historical record only).

All manual visual audit revisions are frozen in work/charmap/charmap_final.json
and documented in work/charmap/charmap_provenance.json.
This script intentionally refuses to mutate charmap_final.json so clean builds
never depend on historical JSONL outputs or overwrite audited mappings.
"""
import json
import sys

CHARMAP = r"e:\Gemini\trustybell_analysis\work\charmap\charmap_final.json"
PROVENANCE = r"e:\Gemini\trustybell_analysis\work\charmap\charmap_provenance.json"

def main():
    cm = json.load(open(CHARMAP, encoding="utf-8"))
    prov = json.load(open(PROVENANCE, encoding="utf-8"))
    # Verify all recorded manual revisions match the frozen charmap (read-only!)
    mismatches = []
    for batch, mapping in prov["manual_visual_audit_revisions"].items():
        for k, expected in mapping.items():
            actual = cm.get(k)
            if actual != expected:
                mismatches.append((batch, k, expected, actual))
    if mismatches:
        print("CHARMAP PROVENANCE MISMATCH:", mismatches, file=sys.stderr)
        return 1
    print(f"[READ-ONLY OK] Frozen charmap ({len(cm)} entries) matches all {sum(len(m) for m in prov['manual_visual_audit_revisions'].values())} provenance revisions.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
