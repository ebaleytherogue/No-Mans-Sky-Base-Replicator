## No Man's Sky Base Replicator v2.0.0 — development draft

**Native Steam gamesave support**

- Replicate base construction using native Steam save copies, readable JSON or standalone `.nmsbase` files. For a native destination, create a verified pair in a new folder or a readable JSON export, together with the replacement base export. Unrelated native bytes, location, ownership and metadata are protected.
- Gamesave Tools decodes native saves, derives private candidate key mappings from a matching readable export, encodes template-matched JSON with at most one construction edit, inspects and validates modern metadata, and backs up paired files. No mapping database is bundled.
- Guided key mapping selection explains that a private field-mapping file translates internal `.hg` gamesave fields and is reusable across compatible saves until the game's mapping changes or additional fields require coverage. The Replicator suggests matching sidecar files and an optional default from Preferences, checks compatibility at each use, and stops with instructions if incompatibility is detected. Users can select a compatible replacement or create one from an exact matching readable JSON export without leaving the active workflow.
- Browse and Preview Bases, Bulk Base Export, Gamesave Base Report Generator, Archive/Shelve/Restore and Duplicate Base Detection and Repair read mapped native copies. Direct native archive, restore and duplicate repair output is not enabled; those workflows create readable JSON. Native preview editing hand-offs remain unavailable, while existing JSON and `.nmsbase` hand-offs continue to work.
- Existing JSON-only workflows remain supported. No new runtime dependencies, network requirement, automatic live access or native overwrite.

Dan independently opened and loaded both the no-change and construction-only edited native test pairs in NMSE and NMS. The same-save integration and other combinations require final portable/manual verification before public release. Unsupported layouts, arbitrary JSON edits, ambiguous keys and unrelated precision changes fail closed. See `NATIVE-GAMESAVE.md`.
