# Final localization integrity
Preserve read-only inputs. Validate the exact proofread keys and hashes before generation, protect CP932 slots for non-BTX candidates, and verify both font tables. Separate the selected PNG set from the historical inventory. Use existing menu states from the local reference during texture packing. Skip unchanged targets. Rebuild reports and verify by in-memory BTX round trips, deliberate input corruption and PNG/DDS checks. Runtime reachability, compressed disc size and console compatibility require separate measurements.
## JP Xbox 360 patch build
Generate a source-dependent patch and a separate playable directory on D:. Do not modify retail files. Use the existing unpacked XEX as the executable input. Patch only JPN pointers and string pools, selected linear BC3 mipmaps and both fonts. In v1.0.2 retain the original codec and frequency table for each modified asset. Require base hashes, exact decoded readback and untouched entries. Validate invalid inputs, record actual sizes, and keep emulator evidence separate from hardware claims.

## Reproduce the JP extracted-directory release

Run the checks from AGENTS.md first. In the project root, with the project Python on PATH:

~~~powershell
python -B scripts/build_patch.py 'D:/Trusty Bell - Chopin no Yume (Japan)'
& C:/Windows/Microsoft.NET/Framework64/v4.0.30319/csc.exe /nologo /optimize+ /main:ApplyPatch /r:System.IO.Compression.dll '/resource:work\delta.zip,delta' '/out:output\TrustyBell-JP-ZHCN-v1.0.2.exe' .\tools\ApplyPatch.cs .\tools\unpack_vmtoc.cs .\tools\RangePack.cs
& ./output/TrustyBell-JP-ZHCN-v1.0.2.exe 'D:/Trusty Bell - Chopin no Yume (Japan)' work/default_jp_unpacked.xex D:/TrustyBell-JP-ZHCN-v1.0.2
& C:/Windows/Microsoft.NET/Framework64/v4.0.30319/csc.exe /nologo /optimize+ /out:work\unpack_bounded.exe .\tools\unpack_vmtoc.cs
& ./work/unpack_bounded.exe D:/TrustyBell-JP-ZHCN-v1.0.2 D:/TrustyBell-verify-v102 .e .bmd .fnt .bop .x3tex .csf
python -B scripts/verify_installed.py 'D:/Trusty Bell - Chopin no Yume (Japan)' D:/TrustyBell-JP-ZHCN-v1.0.2 D:/TrustyBell-verify-v102 1.0.2
# Local comparison only. Requires the JP, v1.0, v1.0.1 and v1.0.2 trees.
python -B scripts/audit_global_memory.py
~~~

Use the project Python interpreter. Choose fresh destination and verification directories for each build. Stop on any nonzero exit code. The installer embeds work/delta.zip, requires both original and unpacked JP executable fingerprints, and never modifies the source directory. Verify the changed DDS mip chains and smoke-test before release. The installer is for Windows and assumes a trusted clean JP installation.

## Opening load compatibility
Hardware report: infinite Now Loading after the opening cutscene. The only eight expanded files on disc are e0020 variants originally using range-only codec 2. Restore their native codec and original frequency tables. Keep the same decoded Chinese bytes. Verify original stream reconstruction, Chinese byte-exact decoding, unchanged decoded sizes, exact TOC edits, and no packed stream above its decoded size. Provide an overlay for the prior release and a separately installed build. Hardware confirmation remains required.

## Global memory review
Keep v1.0.1 for the controlled opening test. In a separate build restore JP codec flags for all assets and reuse original frequency tables. Require the same translated decoded hashes. Scan all 1,107 entries for decoded growth and compressed expansion. Compare raw bytes and aligned I/O scenarios separately. Do not infer heap measurements from file sizes. Keep the desktop validation memory bounded and stream unchanged files.

## v1.0.3 status and duplicate text
Audit all JPN records, short and long out-of-table CP932 strings and extracted resources for duplicate labels. Rebuild from the verified v1.0.2 executable with a reproducible text overlay. Keep non-JPN data, controls, images, fonts, TOC, compression and file size unchanged. Require exact encoded readback, font coverage, bounded string writes, a reversible overlay and hardware status-screen retest. Leave internal identifiers alone.
Extend to the four English entries in agg01, lnt07 and zzz01. Check decoded ranges, native compression, size and hashes against v1.0.2. Preserve historical builds.

## v1.0.3 final build and acceptance
The final scope includes seven events with tutorial, numbering, UI and dialogue edits plus the executable. Keep v1.0.2, its decoded verification tree and work/delta.zip as immutable inputs. Build the additional localized delta with Python scripts/build_ui_overlay.py. Compile the v1.0.2 installer recipe with work\ui103\delta.zip in place of work\delta.zip and output\TrustyBell-JP-ZHCN-v1.0.3.exe as destination. Install into D:/TrustyBell-JP-ZHCN-v1.0.3-Final using the original JP inputs. Use fresh paths for a new build.

~~~powershell
$assets=(Get-Content output/porting_audit/ui103.json -Raw -Encoding utf8 | ConvertFrom-Json).decoded.PSObject.Properties.Name | Where-Object {$_ -ne 'default.xex'}
& ./work/unpack_bounded.exe D:/TrustyBell-JP-ZHCN-v1.0.3-Final D:/TrustyBell-verify-v103 @assets
python -B scripts/verify_installed.py 'D:/Trusty Bell - Chopin no Yume (Japan)' D:/TrustyBell-JP-ZHCN-v1.0.3-Final D:/TrustyBell-verify-v103 1.0.3
python -B scripts/package_ui_overlay.py
~~~

The verifier checks new decoded assets and uses prior decoded evidence only for resources also checked against their packed v1.0.2 bytes. Keep original songs and technical IDs in non-JPN blocks intact. Verify names against JPN menu and party tables, and review both font glyph sheets. Release the two HDD archives separately.

## v1.0.4 tutorial and names
Input is the final v1.0.3 HDD tree. The first movement step succeeded but attack was blocked after voice 8 with an empty hint. Preserve all three tutorial pointer tables byte-for-byte from JP, including empty slots, retain control sequences and field lengths for interactive prompts, verify strictly increasing addresses in every JPN block. Rebuild any shared or backward references without touching script logic or other languages. Use bounded space in the existing mapped read-only JPN pool and verify each original item table VA before restoring long names. Reject new sections, executable code edits, new glyphs, changed decoded lengths, new compression flags or new 4 KiB overruns. Publish reversible HDD archives and isolate retail tutorial as a diagnostic control. Console input still requires actual hardware retest.

## v1.0.4 global freeze review
Audit the actual layered v1.0.3 + v1.0.4 content. Match waits, pages, alignment, voice, selections, substitutions and timing tags to retail across all 16,744 records. Allow translation-dependent line wrapping, separately enumerate it. Recover the split lines in zzz01. Keep literal percentages full-width and formatted substitutions unchanged. Verify every touched packed stream against decoded content, inventory all 1,107 sizes and flags. Hardware input and timing are outside desktop readback.

## Final v1.0.4 reproduction
Use the verified v1.0.3-Final tree and its decoded verification inputs. Use a fresh staging/check directory for independent runs. Build scripts/build_ordered_text.py with scripts/restore_controls.py, compile tools/PackEvents.cs with ApplyPatch.cs, RangePack.cs, unpack_vmtoc.cs and System.IO.Compression.dll using /main:PackEvents /optimize+ into work/pack_events.exe. Run work/pack_events.exe work/ui104/decoded D:/TrustyBell-JP-ZHCN-v1.0.3-Final work/ui104/patch. Copy the unmodified index.vmtoc to work/ui104/patch only as unpacker input. Unpack the .e paths listed in ordered104.json decoded with work/unpack_bounded.exe into work/ui104/check. Run scripts/verify_freeze104.py and scripts/package_ordered_text.py with UTF-8 Python. Keep the output archives separate. The v1.0.3 installer alone does not include these edits.

## Status label hotfix
The console only rendered 生 for JPN menu ID 55. Inspect both fonts and installed menu bytes. Fit the original HP byte budget without changing surrounding addresses. Preserve the eight redirected names, all pointer tables, all other languages, event files and tooltips. Verify ZIP and rollback readback. No assumption about the exact runtime truncation mechanism.
User prefers 生命. Test normal two-character and one-cell pair builds. For the one-cell version preserve every original glyph and BC section, use a new double-byte slot and adapt each hand-drawn face independently. Require JP decoded size ceiling, paired TOC, native codec, full readback and four-file rollback.

## v1.0.4b normal-size life label
The user rejected the compressed pair. Match the status layout by its neighboring ten big-endian rows. Give JPN item 55 two regular 40-unit cells, keep the font size, height, alignment and positions intact. Start with the existing Life two-code build, check both normal glyphs on both installed font configurations, and require an executable-only package with reversible LifePair rollback.

## v1.0.4c menu spacing
Use the v1.0.4b executable as the pinned baseline. Move the combined save/load level and digits left 24 layout units, targeting clearance from both a five-character name and the thumbnail. Shift the right-hand menu hints together by about 16 units, with smaller movements near paging labels. Check table shapes and dynamic coordinate loads before writing. Preserve hidden controls, shared constants, normal-size life, Y positions, fonts and assets. Require a byte allowlist, matching icon/text movement, executable-only ZIP readback and exact rollback. Review save/load, item mode transitions and long names on console.
PS3 translation handoff: partition all BTX locations once, retain control differences and ambiguous matches for review, verify source IDs and export separate PS3-exclusive container textures and changed UI. No game writes or inferred final fit.
PS3 v1.0.1: pin the reported v1.0 binary and asset delta. Fit three oversized Japanese pools using editorial overrides, never reclaim another language. Recheck all translated rows, original unfilled entries and non-Japanese subblocks. Generate a standalone overlay installer with full input and output fingerprints, no external tools. Test clean source and refusal of existing output.

## PS3 v1.0.1 superseding acceptance
User requires full Chinese text. Discard the preliminary shortened build. Adjust only JPN/USA boundaries by 4, 22, 2 bytes in e4102/e6054/e8042 respectively. Preserve all cues, counts, BTX lengths and five other language regions. Use prebuilt EBOOT_skipT.BIN matching the existing installer variant. No runtime code edits. Run scripts/ps3_final101.py from root, compile tools/Apply101.cs with Framework64 csc /r:System.IO.Compression.dll /resource:work\ps3_final101\data.zip,payload then generate work/ps3_final101/overlay and run scripts/ps3_verify101.py.
