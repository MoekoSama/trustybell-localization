"""Inspect & decrypt PS3 JP Reprise EBOOT.BIN -> work/ps3_audit/EBOOT.elf (strictly read-only on source!)."""
import os
import subprocess

SCETOOL_DIR = r"e:\Gemini\trustybell_analysis\work\ps3_tools\trueancestor\TrueAncestor_PKG_Repacker_2.10"
SCETOOL_EXE = os.path.join(SCETOOL_DIR, "tool", "scetool.exe")
PS3_EBOOT = r"D:\Trusty Bell - Chopin no Yume Reprise (Japan)\Trusty Bell - Chopin no Yume Reprise (Japan)\PS3_GAME\USRDIR\EBOOT.BIN"
OUT_ELF = r"e:\Gemini\trustybell_analysis\work\ps3_audit\EBOOT.elf"


def run_sce(args):
    res = subprocess.run([SCETOOL_EXE] + args, cwd=SCETOOL_DIR, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0:
        raise RuntimeError(f"scetool rc={res.returncode}\n{res.stdout}\n{res.stderr}")
    return res.stdout + res.stderr


def main():
    assert os.path.isfile(SCETOOL_EXE), f"Missing {SCETOOL_EXE}"
    print("=== scetool -i EBOOT.BIN ===")
    info = run_sce(["-i", PS3_EBOOT])
    print(info)
    os.makedirs(os.path.dirname(OUT_ELF), exist_ok=True)
    print("=== Decrypting EBOOT.BIN -> EBOOT.elf ===")
    out = run_sce(["-d", PS3_EBOOT, OUT_ELF])
    print(out)
    hdr = open(OUT_ELF, "rb").read(16)
    print(f"Decrypted ELF size={os.path.getsize(OUT_ELF):,} B, magic={hdr[:4]!r}")
    assert hdr[:4] == b"\x7fELF", "Decrypted output is not ELF!"


if __name__ == "__main__":
    main()
