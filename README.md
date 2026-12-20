# Trusty Bell: Chopin no Yume / Reprise — Simplified Chinese Localization Toolkit

Engineering scripts, binary format analyzers, C# patch installers, localization corpora, charmaps, and technical specifications for **Trusty Bell: Chopin no Yume** (Xbox 360 JP, `4E4D07D5`) and **Trusty Bell: Chopin no Yume Reprise** (PS3 JP, `BLJS10023`).

> **Legal & Clean-Repo Notice**: This repository contains **only** original engineering code, documentation, metadata, charmaps, and community Simplified Chinese translation text. No retail executables (`default.xex` / `EBOOT.BIN`), encrypted keys, retail font binaries, game archives, or copyrighted game artwork are included.

## Project Scope & Releases

### 1. Xbox 360 JP (`4E4D07D5`) — `v1.0.4c` Baseline
- **Text & BTX Engine**: Strict Mode A zero-delta, strictly sequential (non-deduplicated) JPN BTX patching across 23 `default.xex` blobs and 738 event `.e` blobs (`16,744` verified records).
- **Native Compression Preservation**: C# `tools/RangePack.cs` + `tools/ApplyPatch.cs` preserving retail LZSS / Range Coder flags and per-file frequency tables in `index.vmtoc`.
- **UI & Anti-Clipping Fixes**: Localized 10-character independent name table (`0x67254`), external item pointer retargeting (`0x2FC280`), status `HP` width expansion (`0x2E57C`: `40 -> 80`), and save/load + 8-menu spacing adjustments (`scripts/build_menu_spacing.py`).
- **Hand-Drawn Font Pipeline**: 3,444-slot Shift-JIS remapped hand-drawn `p1.fnt` / `p1_g.fnt` rebuild scripts (`scripts/build_handdrawn_fonts.py`) and charmap (`output/font_rebuild/new_charmap.json`).

### 2. PS3 JP Reprise (`BLJS10023`) — `v1.0.1`
- **Uncompressed `FILE` Archive Pipeline**: Zero-delta sparse patching across 5 uncompressed PS3 archives (`btldata.files`, `campdata.files`, `cfdata.files`, `evdata.files`, `root.files`; 594 modified entries) via standalone .NET installer (`tools/Apply101.cs` / `tools/ApplyPS3Patch.cs`).
- **Text & BTX Capacity**: Full `18,954` JPN BTX location inventory (`16,892` filled Simplified Chinese entries across 23 `EBOOT.elf` blobs + 749 event blobs). Preserves intact Chinese on all 3 tight 7-language blocks (`e4102.e#0`, `e6054.e#0`, `e8042.e#0`) by adjusting adjacent `USA ` subblock boundaries without emptying any language.
- **`EBOOT.elf` Localization & Layout Fixes**: Localized 12-character name table (`0x494610`, adding Crescendo & Serenade), all 431 external item pointers (`0x778c88`, 5 short slots retargeted to unused Blob 14 JPN tail), 16 non-BTX shop names, Status `HP` width (`0x45156c`: `40 -> 80`), Save level X (`0x467cac`: `240 -> 216`), save hints, and all 9 JPN menu top-bar layouts.
- **NTX3 Texture & Hand-Drawn Font Pipeline**: Verified RSX GTF `NTX3` (`0x86/0x88` tight & `0xA6/0xA8` linear-pitched multi-mip DXT) encoder/decoder across 79 texture targets, plus 3,528/3,530-slot PS3 hand-drawn font rebuild (`scripts/ps3_build_04_build_fonts.py`, charmap in `output/font_rebuild/ps3_charmap.json`).

## Repository Layout

- `scripts/` — Python 3.12 analysis, BTX/NTX2/NTX3/FONT codecs, verification, and build pipelines
- `tools/` — C# (.NET Framework 4.x) standalone patchers, unpackers, and native Range Coder packers
- `output/PS3_translation/` — PS3 Reprise localization tables, glossary, and translation prompt
- `output/PS3_review/` — PS3 translation QA review ledgers
- `output/porting_audit/` — Xbox 360 `v1.0.4c` final proofread text and audit JSONs
- `output/font_rebuild/` — Xbox 360 & PS3 Shift-JIS character mapping tables (`*.json`)
- `output/*.md` — Technical porting manuals, PS3 Reprise feasibility report, and installation guides
- `refs/` — Reference format notes (`docs_ps3-assets.md`, `scripts_unpack_ps3.py`)
- `AGENTS.md`, `Tech-Spec.md`, `MEMORY.md` — Engineering rules, specifications, and verified project memory

## Requirements

- Python 3.12+ with `Pillow` and `NumPy`
- Windows `.NET Framework 4.x` (`csc.exe`) for building `tools/*.cs`
- User-supplied clean retail game dump (Xbox 360 `4E4D07D5` or PS3 `BLJS10023`)
