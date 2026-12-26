# Change Log

This file records user-facing changes to the No Man's Sky Base Replicator.

## [Unreleased]

### Added

- **Read-only 3D Base Viewer and Base Explorer:** Browse individual exports, export folders, gamesaves, and configured archive, shelf, and placeholder libraries; preview highlighted bases in independent, resizable offline windows. Includes Points and optional Shapes, camera controls, ground guides, electrical/logic visibility, elevation highlighting, and part search. A configurable shared model folder supports existing Aligner-compatible packs.
- **Send Base to Workflow:** Carry an exact selected record into a compatible replication, inspect/repair, archive/shelve, restore, or placeholder operation. The explorer retains its selection; normal validation, destination selection, and export confirmations remain required.

### Changed

- **Redesigned Windows workflow selection:** The opening screen now presents all eight workflows as equally sized, dedicated buttons, with **Replicate a Base** launching its own four-step wizard. The landing page no longer has a page number or Next button, and workflow navigation provides a clear return to the selection screen without changing the underlying base management operations.

### Fixed

- **Viewer-to-workflow window focus:** Sending a base to a workflow brings the main Replicator and its dialogs to the foreground on Windows while leaving the viewer open. Canceling the handoff returns focus to the existing viewer without resetting its selection or camera.
- **Windows portable build:** Resolve the 3D Viewer HTML template from the repository root rather than the generated PyInstaller spec directory, preventing a missing-data-file build error.
