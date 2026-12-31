# Native gamesave support (v2.0.0 development)

**Modern Steam player saves, on user-selected disposable copies only.** No-change and construction-only modified native pairs from a private current Steam save were manually accepted in NMSE and No Man's Sky. All native output is separate; direct/live save replacement remains prohibited. Existing JSON and `.nmsbase` workflows remain supported, without a mapping or native dependency.

## Read and replicate native saves

- **Replicate a Base:** each gamesave input accepts `.json` or `save*.hg`. Source and destination may be the same native save, different native saves, or mixed JSON/native files. A standalone `.nmsbase` can also supply construction. Select a trusted complete local mapping for each native input; the destination must have its corresponding `mf_save*.hg` alongside it. Native-to-native and JSON-to-native full gamesave replication requires equal verified save versions. Standalone base exports have no version field, so construction keys must all be supported by the destination map and values must fit its verified text encoding.
- For a native destination select **native pair** (a new folder that must not exist, with the original slot filenames and a `replicated-base.nmsbase` companion) or **readable JSON** (new `.json` and `.nmsbase` files). The native destination's location, owner, identity, unrelated values and original raw bytes are preserved; only the selected `Objects` value and required metadata size words change. The existing ownership controls affect only the companion export. For a JSON destination, the usual JSON and `.nmsbase` output remains unchanged, including its existing Python numeric representation and formatting.
- **Browse and Preview Bases**, **Bulk Base Export**, **Gamesave Base Report Generator** read native copies with a mapping. Native explorer preview hand-offs to editing workflows and the companion Aligner are still gated; start Replicate a Base explicitly. The existing JSON/base-file hand-offs remain unchanged.
- **Archive, Shelve, and Restore** and **Duplicate Base Detection and Repair** can read mapped native copies, with the same existing verification and explicitly selected new readable JSON output for modified saves. Their direct native-output paths are deliberately not enabled: removing entire records, changing base type, and restoration have distinct verification requirements beyond construction-only replication.

## Gamesave Tools

- **Decode Gamesave to JSON:** choose raw-key diagnostic output (no mapping) or readable JSON with a complete map. Existing exports are never replaced.
- **Derive Private Key Mapping from Matching JSON:** compare a native copy and the user's corresponding readable JSON export. Require matching ordered structure, exact-decimal scalar values and one-to-one keys. The private candidate map is not universal; equal-valued siblings cannot independently establish key identity. Do not redistribute it.
- **Encode JSON to Native Gamesave (template required):** select a verified native template pair and its exact readable JSON export, optionally with *one* selected planetary base's `Objects` array changed. All other logical values must match at exact decimal precision, including numeric vs Boolean types. If unchanged, the original payload is re-encoded. If one array differs, splice only its native bytes. Reject arbitrary changes, multiple edited arrays, new/deleted base records, unknown mappings, unrelated precision changes, and version mismatch. This is not an unrestricted general-purpose save editor. Output is a new folder. The same native construction-edit verification process applies.
- **Inspect Gamesave Metadata / Validate Gamesave Integrity:** require matching modern 432-byte `0x7D4` metadata. Show slot, sizes, metadata version, timestamp and SHA-256 fingerprints; verify framing, decompression, JSON structure, decryption, sizes and slot. This is a structural integrity check, not authentication or proof of loadability for every save version.
- **Back Up Gamesave Files:** verified original bytes copied to a newly created folder. No overwrites or slot renaming.

## Local mapping and precision

**A key mapping file is a field-mapping dictionary for native `.hg` gamesaves.** It translates the game's internal field names into readable field names. Once created, the same mapping can be reused across compatible gamesaves until the game developers change that mapping; a new mapping may also be necessary if a save contains fields not covered by the existing file. It is not necessary to generate one for every gamesave or save point.

**The Replicator checks mapping compatibility at every use.** If the check detects that a mapping is incompatible, the current workflow stops immediately before proceeding with the gamesave. The application notifies the user that a compatible replacement mapping is required and explains how to proceed: browse for a compatible trusted map, or use **Create New Private Mapping** with an exact matching readable JSON export of the selected native save. The workflow can continue only with a compatible mapping; the user can also cancel without processing the gamesave. The checks detect missing field mappings, structural errors and key collisions, but cannot independently determine whether a game update changed the meaning of an otherwise valid key.

No mapping database is shipped or downloaded. Use a trusted, authorized UTF-8 JSON object such as `{"nativeKey":"ReadableKey"}` (illustrative names only). Include identity mappings for already-readable keys. Full coverage of the selected payload and unambiguous mappings are required; unknown or ambiguous keys fail closed. The candidate mapping can be generated locally from your own matching readable export. Inferred key identity is conditional on matching field order and values.

### Using the Windows mapping dialog

1. Select a disposable native Steam save copy (for example, `save8.hg`). The mapping is a separate JSON dictionary translating internal field names into readable names, not the save itself or its full JSON export. It is needed for readable native workflows, not existing JSON-only or `.nmsbase` workflows, raw native diagnostics, metadata inspection, validation or backup.
2. If you already have a trusted map, the dialog suggests `save8.private-key-map.json` alongside the selected save, followed by the optional **Default native gamesave key mapping file** in Preferences. Browse to a different map if needed. Select **Validate and Continue**. Coverage and key-collision checks are performed against the selected native payload; these checks cannot independently certify each key's semantic identity.
3. If no map is available, open the same disposable native save in NMSE or another trusted editor and export its readable JSON without editing or resaving the native file. The export must correspond to the exact save point, with matching field order, structure and exact scalar values. Select **Create New Private Mapping** in the dialog, choose that readable JSON export, confirm the limitations and save a new mapping file. The suggested name is `save8.private-key-map.json`. The Replicator compares the files, rejects inconsistent or ambiguous mappings, and resumes the original workflow when the map is created. Existing mapping files are never overwritten.
4. Keep the map private. Optionally select **Use this mapping as my default in Preferences** to reuse it; the default may also be chosen or cleared in Preferences. Each selected native save is still checked. A game update or different save containing unfamiliar keys may require a newly derived map. A failed check lets you select or create another mapping without leaving the workflow; Cancel returns without proceeding. The standalone **Gamesave Tools → Derive Private Key Mapping from Matching JSON** provides the same creation process outside any other workflow.

The native format is preserved byte-for-byte outside the chosen destination `Objects` array; the original Latin-1 text and trailing NUL remain intact. Native construction copies preserve numerical token spellings and string bytes, translating only mapped key tokens where needed. JSON/base export source fragments preserve their lexical values for native output; unsupported literal characters outside the verified Latin-1 encoding are rejected. Source/destination versions must agree when available. Native-to-readable JSON export preserves numeric lexemes. Existing standard JSON-only workflows, JSON-destination mixed workflows and `.nmsbase` companion exports use the existing Python JSON number representation, not a byte-identical reverse conversion. A template encoding rejects any nonconstruction precision loss instead of silently rewriting all data.

## CLI examples

```powershell
python main.py native decode C:\Copies\save.hg --raw --output C:\Copies\raw.json
python main.py native decode C:\Copies\save.hg --mapping C:\Private\keys.json --output C:\Copies\readable.json
python main.py native derive-map C:\Copies\save.hg --reference C:\Copies\matching-export.json --output C:\Private\keys.json
python main.py native list C:\Copies\save.hg --mapping C:\Private\keys.json
python main.py native inspect C:\Copies\save.hg
python main.py native validate C:\Copies\save.hg
python main.py native backup C:\Copies\save.hg --output-dir C:\Copies\Backup-1
python main.py native encode --template C:\Copies\save.hg --json C:\Copies\edited.json --mapping C:\Private\keys.json --output-dir C:\Copies\Encoded-1
python main.py replicate --source C:\Copies\save.hg --source-base 1 --destination C:\Copies\save.hg --destination-base 2 --destination-mapping C:\Private\keys.json --native-output-dir C:\Copies\Replicated-1
python main.py replicate --source C:\Copies\source.nmsbase --destination C:\Copies\save.hg --destination-base 2 --destination-mapping C:\Private\keys.json --output-prefix C:\Copies\readable-replication
```

Separate native sources require `--source-mapping`. Same native file can reuse `--destination-mapping`. Use `--output-prefix` for normal JSON and base sidecar outputs, `--native-output-dir` for a native destination pair and base sidecar. JSON-only invocation remains unchanged. Duplicate CLI analyze/repair also accepts `--mapping` for a native input with readable JSON repair output. All output directories/files must be new; their parents must exist. Native output uses the destination slot and cannot be retargeted by renaming.

## Verification and release gates

Dan manually confirmed the no-change re-encoded pair opens in NMSE and loads in NMS, then confirmed the separately generated construction-only native replication pair opens in both and its replicated construction is correct (reported 2026-12-31). Private real-file checks established exact-decimal equality with the corresponding NMSE JSON and report/base parity. The construction test copied only the selected `Objects` array and verified every unrelated byte and logical value plus unchanged originals. Only metadata size words 14/15/21 changed where needed; the original timestamp and unknown metadata are preserved. The independently validated same-save workflow enables the separate-output integrated native replication path. Other input combinations and template encoding have synthetic tests but need additional real-game acceptance before broad compatibility is claimed.

Run `python -m unittest discover -s tests`, `node tests/test_preview_renderer.cjs`, and `node tests/test_preview_gpu.cjs` after significant changes and each build. Synthetic tests cover LZ4, numeric precision, non-ASCII bytes, mapping, metadata integrity, exact-span edits, cross-save and mixed input, type-strict comparisons, destination identity, source staleness, collisions, partial-write and verification rollback, and CLI/GUI routing. The actual game is never launched automatically. Keep all private real fixtures and local mappings outside Git; `_gamesaves/` is ignored and excluded from portable packaging.

Manual acceptance: use disposable copies only; check native input selectors, mapping cancellation, both output formats, ownership options on the companion export, mixed-format cases, template encoding, native input to read-only and JSON-output workflows, offline operation, and output collision refusal. Load newly generated candidate pairs independently in NMSE and NMS under the user's manual control. Do not overwrite live saves. GOG, Xbox, consoles, legacy metadata, contextual mappings and account/settings are unsupported. Direct native archive/shelf/restore/duplicate outputs, arbitrary JSON encoding, native preview editing hand-offs, and direct live writes remain gated until separately verified. No promise of universal compatibility is made.

## License and implementation provenance

Independent Python implementation of documented format facts; no NMSE, libNOM.io, or third-party proprietary mappings/assets were incorporated. MIT license remains intact; no new runtime dependency. Raw bounded LZ4 block encoder and decoder and six-round XXTEA metadata cipher are implemented independently, validated with fabricated vectors and a private real pair. Unknown metadata remains untouched. Reference format notes:

- Jeff Rose, `nms-save-editor` (MIT OR Apache-2.0): https://github.com/jeffrose/nms-save-editor
- Data framing: https://github.com/jeffrose/nms-save-editor/blob/main/docs/format/save-file.md
- Metadata: https://github.com/jeffrose/nms-save-editor/blob/main/docs/format/metadata.md
- Raw LZ4 format: https://github.com/lz4/lz4/blob/dev/doc/lz4_Block_format.md
- NMSE reference only: https://github.com/vectorcmdr/NMSE
