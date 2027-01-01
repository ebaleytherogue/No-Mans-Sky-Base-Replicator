## No Man's Sky Base Replicator v1.4.0

This proposed release introduces a visual way to explore and manage your No Man's Sky bases. You can now get an idea of what a base looks like without first installing it into a gamesave slot and launching the game.

### New 3D Base Viewer

- Preview highlighted bases from source and destination selections in all three replication workflows, including the final review screen.
- Preview bases during archiving, shelving, and restoration, including proposed placeholders and existing restore destinations. Inspect an individual export or compare records in a duplicate finding before deciding which record to retain.
- Open independent, resizable preview windows without disturbing the current workflow or its selected bases. The viewer is read-only and offers Points and optional Shapes, orbit, pan, zoom, Top/Front/Side and fit-to-view controls, adjustable ground and lower reference planes, electrical and logic visibility controls, highest/lowest part highlighting, and part search and focus.
- The viewer runs locally in an embedded companion process. It does not change the source file, base ownership, location, or construction. Terrain, textures and lighting are not reconstructed. Objects with unavailable or unusable meshes are displayed as points.

### Browse and Preview Bases

- A new launch-screen workflow lets you explore a single `.nmsbase` file, a folder of base exports, a gamesave JSON file, or the configured Archived, Shelved and Placeholder Bases libraries.
- Search the base list and view the selected construction alongside its metadata, including source, saved object count, base type, ownership, galactic address, galaxy where available, and model coverage.

### Send Base to Workflow

After identifying a base in the standalone explorer, send it directly to a compatible workflow without reselecting the source. The exact gamesave record path or export file is carried forward, even if names are duplicated.

| Selected source | Compatible workflows and remaining choices |
|---|---|
| Individual or folder-based `.nmsbase` with a galactic address | Replicate (choose a destination gamesave and base); Inspect or Repair (opens the export directly). |
| Recognizable export without a galactic address | Inspect or Repair only. |
| Base within a gamesave | Replicate (choose the same or a different destination gamesave and a destination base); Archive or Shelve (eligible planetary records only, preselected in the archive workflow). |
| Configured archived or shelved base | Replicate; Inspect or Repair; Restore (regular catalog records only, choose destination gamesave and original or other location). Experimental type exports cannot be restored. |
| Valid configured placeholder | Replicate; Inspect or Repair; Use as Shelving Placeholder (choose gamesave and target bases; the unchanged configured placeholder is preselected in the shelving options). |

Folder-level reporting, ownership stripping, bulk export and duplicate repair are not individual-record handoffs. The source record is revalidated before handoff; if it changed since browsing, reopen the explorer. On Windows, the main Replicator and its workflow dialogs come to the foreground when a base is sent, leaving the explorer open with its selection and camera view intact. Canceling the handoff returns focus to the explorer. Existing confirmation prompts, validation, ownership/location preservation and new-file output rules still apply.

### Share the Aligner's 3D Models

- A new **3D object models location** preference allows the Replicator to reference the same existing model folder as the No Man's Sky 3D Base Aligner. This is optional; Points mode works without models or the Aligner installed.
- Shapes is unavailable when no compatible models are found for the selected base. A valid model library is not required to preview construction positions.
- Model assets are not bundled or modified. See [VIEWER-LICENSING.md](../VIEWER-LICENSING.md) for the authorized viewer source reuse and separate model attribution. The Replicator remains MIT licensed.

### Windows Portable Build and Compatibility

The new Qt WebEngine runtime increases the portable application's size. The viewer is separate from the existing Tkinter workflow and does not require a browser or an internet connection. All previous replication, archive, report and repair workflows remain available.

The corresponding configurable model-folder enhancement for the Aligner is planned separately; it is not included in this release.

### Pre-release verification (development status)

All 67 Python automated tests passed, covering the prior functions, read-only preview data,
model validation, exact duplicate-name handoff, cancellation, authenticated local viewer
communication, and the Windows foreground-permission and handoff activation sequence. The JavaScript renderer harness passed Points/Shapes, visibility filtering,
part focus, ground controls, camera views and input immutability checks.

The native Qt WebEngine startup smoke test could not complete in the restricted development
environment: Qt WebEngine failed during initialization even in a minimal standalone Qt test.
The isolated companion process returned an error while the main Replicator remained responsive.
The initial v1.4.0 portable build was tested on a normal Windows desktop and the handoff focus issue identified during that test has been addressed. Rebuild the portable ZIP and verify the revised foreground behavior for successful and canceled handoffs before publishing. The revised portable package has not yet been built or desktop-tested.
