"""PS3 Build Stage 07: Package final verified PS3 release archive output/TrustyBell-PS3-JP-ZHCN-v1.0.zip
containing ONLY:
- ApplyPS3Patch.exe (standalone Windows .NET patcher)
- ps3_delta.zip (compact sparse binary deltas + manifest.json)
- tools/scetool/{tool/scetool.exe, tool/zlib1.dll, tool/msvcr100.dll (if present), data/keys}
- 安装说明-PS3-v1.0.md
Verifies archive CRC & member readback SHA-256!
"""
import hashlib
import json
import os
import zipfile

ROOT = r"e:\Gemini\trustybell_analysis"
BUILD_DIR = os.path.join(ROOT, "work", "ps3_build")
SCE_SRC = os.path.join(ROOT, "work", "ps3_tools", "trueancestor", "TrueAncestor_PKG_Repacker_2.10")
OUT_ZIP = os.path.join(ROOT, "output", "TrustyBell-PS3-JP-ZHCN-v1.0.zip")
OUT_MANIFEST = os.path.join(BUILD_DIR, "release_zip_manifest.json")


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    files_to_pack = [
        (os.path.join(BUILD_DIR, "ApplyPS3Patch.exe"), "ApplyPS3Patch.exe", zipfile.ZIP_DEFLATED),
        (os.path.join(BUILD_DIR, "ps3_delta.zip"), "ps3_delta.zip", zipfile.ZIP_STORED),  # already compressed!
        (os.path.join(ROOT, "output", "安装说明-PS3-v1.0.md"), "安装说明-PS3-v1.0.md", zipfile.ZIP_DEFLATED),
        (os.path.join(SCE_SRC, "tool", "scetool.exe"), "tools/scetool/tool/scetool.exe", zipfile.ZIP_DEFLATED),
        (os.path.join(SCE_SRC, "tool", "zlib1.dll"), "tools/scetool/tool/zlib1.dll", zipfile.ZIP_DEFLATED),
        (os.path.join(SCE_SRC, "data", "keys"), "tools/scetool/data/keys", zipfile.ZIP_DEFLATED),
        (os.path.join(SCE_SRC, "data", "ldr_curves"), "tools/scetool/data/ldr_curves", zipfile.ZIP_DEFLATED),
        (os.path.join(SCE_SRC, "data", "vsh_curves"), "tools/scetool/data/vsh_curves", zipfile.ZIP_DEFLATED),
    ]
    # Check if scetool needs libeay32.dll or other DLLs from TrueAncestor tool dir
    for extra_dll in ("libeay32.dll", "msvcr100.dll"):
        p = os.path.join(SCE_SRC, "tool", extra_dll)
        if os.path.isfile(p):
            files_to_pack.append((p, f"tools/scetool/tool/{extra_dll}", zipfile.ZIP_DEFLATED))

    expected_hashes = {}
    with zipfile.ZipFile(OUT_ZIP, "w") as zf:
        for src, arcname, comp in files_to_pack:
            assert os.path.isfile(src), f"Missing release file: {src}"
            expected_hashes[arcname] = {"size": os.path.getsize(src), "sha256": sha256_file(src)}
            zf.write(src, arcname=arcname, compress_type=comp)

    # Full CRC + member SHA-256 readback verification!
    with zipfile.ZipFile(OUT_ZIP, "r") as zf:
        bad = zf.testzip()
        assert bad is None, f"ZIP CRC error on {bad}"
        for arcname, meta in expected_hashes.items():
            raw = zf.read(arcname)
            assert len(raw) == meta["size"], f"Size mismatch on {arcname}"
            assert hashlib.sha256(raw).hexdigest() == meta["sha256"], f"SHA-256 mismatch on {arcname}"

    zip_size = os.path.getsize(OUT_ZIP)
    zip_sha = sha256_file(OUT_ZIP)
    rep = {
        "release_zip": OUT_ZIP,
        "size_bytes": zip_size,
        "size_mb": round(zip_size / 1024 / 1024, 2),
        "sha256": zip_sha,
        "members": expected_hashes,
        "crc_test_pass": True,
    }
    json.dump(rep, open(OUT_MANIFEST, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"=== FINAL PS3 RELEASE PACKAGE VERIFIED ===")
    print(f"ZIP: {OUT_ZIP}")
    print(f"Size: {zip_size:,} B ({rep['size_mb']} MB) | SHA-256: {zip_sha}")
    print(f"Members ({len(expected_hashes)}): {list(expected_hashes.keys())}")


if __name__ == "__main__":
    main()
