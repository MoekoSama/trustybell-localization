# Project Instructions

Created: 2026-12-19. Project: trustybell_analysis. Scope: this project only.

## Project startup

- Before changing project files or external state, read this file, `README.md`, `MEMORY.md`, and `ENGINEERING-GUIDELINES.md` when present. Treat lowercase equivalents as the same files.
- Project-specific rules here take precedence over global defaults. Keep project-specific commands, architecture, constraints, verification, and deployment guidance here.
- If `README.md` or `MEMORY.md` is missing, check `C:\Users\Dell\.codex\templates\` for a matching template. Create it with obvious project details filled in before implementation. Ask once for any required details that cannot be inferred.
- `MEMORY.md` records durable project context: decisions, tradeoffs, pitfalls, user corrections, useful references, and non-secret operational notes. Never store secret values. Do not duplicate facts obvious from the code.
- Record durable project learnings in `MEMORY.md` when relevant, and state in the completion report whether it changed.

## Project overview

- Purpose: Audit Trusty Bell JP Xbox 360 localization assets and port feasibility
- Tech stack: Python, Pillow, C#
- Package manager: No lockfile detected
- Main directories: scripts/, tools/, refs/, work/, output/

## Commands

- Setup: Use `C:\Users\Dell\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe` and local game/mod inputs listed in `MEMORY.md`
- Rebuild text corpus (read-only charmap, atomic staging): `python scripts/build_triline_corpus.py [--proofread work/human_proofread.json]`
- Audit per-blob BTX byte capacity: `python scripts/audit_btx_capacity.py`
- Strict texture validation / non-DXT export: `python scripts/extract_textures.py --only-non-dxt`
- Verify (fail-closed + automated regression tests): `python scripts/verify_outputs.py --run-tests`
- Build/deploy: See Tech-Spec.md for the verified Windows installer and extracted-directory workflow

## Engineering workflow

- For complex changes, define acceptance criteria, risks, constraints, tasks, and verification steps in the project's existing PRD, tech spec, API contract, or equivalent before implementation.
- Keep changes focused, follow existing patterns, preserve user changes, and prefer the simplest maintainable solution.
- Verify with relevant tests, type checks, lint, runtime checks, or artifact review when available. Report limitations clearly.


## Release inputs and acceptance

- Follow Tech-Spec.md and output/PORTING_MANUAL_Xbox360_JP_ZHCN.md for current results. The original extraction report and earlier memory counts refer to prior builds.
- Retain both English menu states in title.bmd by user request. Do not edit the external PNGs or the translation pack.
- Match every future missing glyph to the existing hand-lettered p1 and heavier p1_g separately. Use the stroke fitting path, preserve non-BTX slots, and check the decoded 2bpp output against the intended character and similar characters. Never silently substitute desktop fonts.
- From the project root use the interpreter above with UTF-8 enabled. Run scripts/audit_final_text.py, scripts/build_charmap_and_audit_text.py, scripts/build_handdrawn_fonts.py, scripts/audit_finished_images.py, scripts/audit_compression_memory_alignment.py, then scripts/verify_outputs.py --run-tests. Stop on failure. Regenerate the image table via build_image_hanzi_assets.build_image_table() when the image selection changes.
- Use output/porting_audit/release_proofread.json for the final text and assets_to_pack for the asset list. Skip unchanged texture records within changed containers. Keep the XEX separate.
