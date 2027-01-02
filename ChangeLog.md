# Change Log

This file records user-facing changes to the No Man's Sky Base Replicator.

## [Unreleased]

### Added

- **Native NMS Gamesaves folder preference (v2.0.0 development):** Configure a separate native `.hg` input folder in File → Preferences. Native file choosers use it; JSON choosers retain the existing gamesave files location. Choose JSON or native input before browsing. Remember browsed locations updates only the corresponding folder, and disabling it preserves both presets. No live-save directory is automatically discovered or opened.

- **Native viewer hand-offs (v2.0.0 development):** Send a mapped native gamesave base directly to Replicate a Base, Archive or Shelve (eligible bases; modified gamesaves are readable JSON only), or a configured compatible 3D Base Aligner. Recheck the original native data, exact base path and private mapping before hand-off. Replication uses the normal native-aware input validation and separate-output safeguards; no original `.hg` file is modified.

- **Guided native key mapping (v2.0.0 development):** Native workflows explain that the private field-mapping file is reusable across compatible `.hg` saves, suggest the matching sidecar or configured default, and validate the chosen map at each use. If incompatibility is detected, stop the workflow and guide the user to select or create a compatible replacement. Create a mapping from an exact matching readable JSON export without leaving the current workflow; optionally remember it in Preferences. JSON-only workflows need no mapping.

- **Native Steam gamesave tools (v2.0.0 development):** Decode explicitly selected player-save copies to raw or mapped readable JSON, derive a private mapping from a matching export, inspect and validate modern paired metadata, and create byte-identical backups. Encode template-matched readable JSON to a new native pair when unchanged or only one construction array differs; reject unrelated edits or precision loss.

- **Native construction replication (v2.0.0 development):** The existing replication wizard and CLI accept JSON, native Steam gamesaves and `.nmsbase` sources, including mixed-format copies. For native destinations choose a new verified native pair folder or readable JSON, plus the companion base export. Preserve the destination's identity, unrelated payload bytes and unknown metadata. Native preview, bulk export, reports, archive/shelve/restore and duplicate repair accept mapped native copies; direct native archive/restore/duplicate output remains gated, with readable JSON output available. No live writes. Dan successfully opened and loaded both no-change and edited native test pairs in NMSE and NMS. Existing JSON-only workflows remain available.

- **Recursive Base Ownership Report (v1.6.2):** Choose whether to include sub-folders immediately after selecting the source folder. The consolidated CSV includes each export's full source folder, local file modification timestamp, and saved base-part count. Progress and an expanded completion summary show cataloged files, folders, parsing results and skipped inaccessible paths; source exports remain untouched.

- **Remember viewer display (v1.6.1):** A new Remember checkbox beside Display retains Points or Shapes across bases and application restarts. Points remains the default when Remember is unchecked; bases without usable meshes fall back to Points without forgetting a saved Shapes preference.

- **Optional companion Aligner hand-offs (v1.6.0):** Send the exact full selected base from any viewer to a compatible NMS 3D Base Aligner installation, or receive a saved adjusted base into a new Replicator window with compatible workflow choices. Both applications stay independent; destination selection, original-file protection and normal export confirmations remain required. Configure or clear the companion folder in Preferences.

- **GPU-accelerated 3D Shapes viewer:** Automatically prefers WebGL 2 when available, using hardware-instanced model geometry, cached GPU buffers, spatial culling and depth testing. Adds renderer selection, GPU resolution presets, adapter and draw-call diagnostics, and a repeatable three-second orbit benchmark. The original Canvas renderer remains available for compatibility and automatic fallback.

- **Read-only 3D Base Viewer and Base Explorer:** Browse individual exports, export folders, gamesaves, and configured archive, shelf, and placeholder libraries; preview highlighted bases in independent, resizable offline windows. Includes Points and optional Shapes, camera controls, ground guides, electrical/logic visibility, elevation highlighting, and part search. A configurable shared model folder supports existing Aligner-compatible packs.
- **Send Base to Workflow:** Carry an exact selected record into a compatible replication, inspect/repair, archive/shelve, restore, or placeholder operation. The explorer retains its selection; normal validation, destination selection, and export confirmations remain required.

### Changed

- **Base Ownership Report column layout (v1.6.2):** Place the owner username immediately before the owner user ID, the source folder immediately after the filename, and parsing status immediately after Forward Z as the last column. Preserve existing metadata and error descriptions.

- **Redesigned Windows workflow selection:** The opening screen now presents all eight workflows as equally sized, dedicated buttons, with **Replicate a Base** launching its own four-step wizard. The landing page no longer has a page number or Next button, and workflow navigation provides a clear return to the selection screen without changing the underlying base management operations.

### Fixed

- **Gamesave Base Report Generator (v2.0.1):** Restore the Generate Reports button for both gamesave JSON exports and mapped native Steam `.hg` copies. The workflow now generates the detailed CSV and Markdown summary after the saved base-part preview, displays progress, and reports unexpected generation errors with an opportunity to retry. Original gamesaves remain unchanged.

- **Viewer destination filename display (v2.0.0 development):** Explicitly offer the already-open gamesave as the replication destination, showing its complete path, or browse for another JSON/native copy without a prefilled filename. This avoids Windows horizontally scrolling the filename field and preserves the existing exact source selection. No intermediate gamesave file is created.

- **Preferences window location (v1.6.2):** Remember the Preferences window's own location across openings and sessions when Remember window location is enabled, including when closed with Cancel or the title-bar X. Otherwise, or if the saved location is no longer reachable, center Preferences over the main application window without changing its size.

- **Pointer-centered viewer zoom (v1.6.1):** Mouse-wheel zoom now follows the pointer in Points and Shapes, matching the Aligner's navigation behavior while preserving orbit, pan and zoom limits.

- **Viewer-to-workflow window focus:** Sending a base to a workflow brings the main Replicator and its dialogs to the foreground on Windows while leaving the viewer open. Canceling the handoff returns focus to the existing viewer without resetting its selection or camera.
- **Windows portable build:** Resolve the 3D Viewer HTML template from the repository root rather than the generated PyInstaller spec directory, preventing a missing-data-file build error.
