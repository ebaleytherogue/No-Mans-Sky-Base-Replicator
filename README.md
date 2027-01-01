# No-Man's-Sky-Base-Replicator

See walkthrough video at https://youtu.be/126goAJrKmM The video pre-dates the addition of the Base Reports features, the Preferences menu item, and a few other things, but you'll get the gist. Now go git it! Aight.

Copy construction between No Man’s Sky planetary bases, archive complete base records, or shelve construction behind a small placeholder and restore it later. Replication replaces the destination’s object list while preserving its location and base metadata. The app works on NMSE exports and writes new files.

## Native Steam gamesave support (v2.0.0 development)

**A key mapping file is a field-mapping dictionary for native `.hg` gamesaves.** It translates internal field names into readable names and, once created, can be reused across compatible saves until the game developers change the mapping. A new mapping may also be needed if another save contains fields not covered by the existing map.

**The Replicator checks the mapping for compatibility at every use.** If the check detects incompatibility, the application stops the current workflow before processing the gamesave, notifies the user that a compatible replacement mapping is required, and explains how to proceed. Browse for another trusted mapping or choose **Create New Private Mapping** using an unedited readable JSON export of the exact same native save (for example, from NMSE). Once a compatible map is available, the workflow can continue; Cancel returns without processing the save. Coverage and collision checks cannot independently verify the meaning of every field.

The guided dialog suggests a matching `save*.private-key-map.json` beside the native save or a default configured in **Preferences**. No map is needed for JSON-only workflows. See the [native gamesave guide](NATIVE-GAMESAVE.md#using-the-windows-mapping-dialog) for step-by-step instructions and limitations.

Choose **Replicate a Base** with JSON, native Steam gamesave copies, or `.nmsbase` sources. Native destinations can create a new verified native pair folder or readable JSON, plus a companion base export. **Gamesave Tools** supports decode, private local key map derivation, template-matched construction-only JSON encoding, metadata checks and backups. Preview, bulk export, reports, archive/shelve/restore and duplicate repair also accept mapped native copies; archive/restore and duplicate repair produce readable JSON. No map is bundled or downloaded. Existing JSON-only workflows and companion Aligner hand-offs are preserved. Do not select live saves. See [Native gamesave guide](NATIVE-GAMESAVE.md) for version, mapping, verification and output limitations.

### After You Import Your Replicated Base
If you wish to manipulate your base in 3D space, use my **[No-Mans-Sky-3D-Base-Aligner](https://github.com/ebaleytherogue/No-Mans-Sky-3D-Base-Aligner)**
project.

### Windows App Launch Screen
![NMS Base Replicator v1.3.0 — Workflow Selection Screen](NMS%20Base%20Replicator_Launch_Screen_v1.3.0_%202026-12-25%20221747.png)

The screenshot shows the previous v1.3.0 launch screen. The current screen adds **Browse and Preview Bases** at the top.

## 3D Base Viewer and Base Explorer

Choose **Browse and Preview Bases** to explore a single `.nmsbase` file, a folder of exports (not recursive), a gamesave JSON, or one of the configured Archived, Shelved and Placeholder Bases libraries. Stored archive and shelf entries require their matching archive sidecar for catalog-based restoration. Filter the list by name, address or filename, then select a record to see its construction, saved object count, ownership, base type, source, galaxy and model coverage.

Independent, resizable viewer windows can also be opened from highlighted source/destination bases in replication (including review), archive/shelve selections and placeholders, stored restore entries and destinations, inspection, and duplicate-base finding records. Opening or closing a preview does not alter the workflow selection or apply a repair. More than one viewer window can remain open.

- **Points** works without a model pack. **Shapes** is enabled only when the selected base has at least one usable matching mesh; other objects remain points. Invalid object positions are skipped and the saved entry count is retained. The compatibility Canvas renderer retains its protective geometry limits; the WebGL 2 renderer removes the old per-frame triangle/vertex drawing caps. The existing safety limits on loading individual and aggregate unique mesh data still apply.
- **Remember** beside Display is unchecked by default (Points). Check it to retain the selected Points or Shapes mode across bases and application restarts. Changing Display while checked saves the new choice. Unchecking it keeps the current view but resets the default for subsequent bases to Points. If a remembered Shapes mode is unavailable for a particular base, the viewer temporarily uses Points without losing the saved mode.
- **Rendering** in Shapes mode defaults to **Automatic (GPU preferred)**. It uses WebGL 2 with a high-performance adapter preference when available and falls back to Canvas 2D if WebGL 2 fails or reports a known software renderer. Select **WebGL 2** to explicitly try it (including software WebGL), or **Canvas (compatibility)** to use the original renderer. The status reports the active backend, adapter name when reported, CPU frame submission time and WebGL draw calls/triangles. Adapter selection ultimately depends on Qt, Windows and the graphics driver.
- Set **GPU resolution** to Balanced (default), Low for slower graphics hardware, or High for sharper rendering on high-DPI screens. Resolution affects mesh rasterization, not model placement, geometry detail, or the saved base. Points and the Canvas fallback do not use this setting.
- **Benchmark (3 seconds)** orbits the current view and reports animation-frame FPS and average CPU frame submission time, then restores the original orbit angle. Compare Automatic and Canvas with the same large base, Shapes mode, window size, filters and camera. The result measures redraw cadence, not a direct GPU timing; record both FPS and the adapter/backend. Results depend on the base, display, graphics driver and other system activity. A disconnected or unsupported adapter is not an error in the base data.
- Orbit/reset, pan, zoom, fit, Top, Front and Side views are available. Drag with the left mouse button to orbit and right-drag or Shift-drag to pan. Scroll the mouse wheel to zoom toward or away from the pointer in Points and Shapes. Click a part or use its ID or saved index to find and focus it. Use the elevation controls to highlight the lowest/highest part origins, and use the adjustable ground and lower reference planes as visual guides.
- Hide electrical/supply connections or electrical logic objects independently. These are view-only filters. There are no construction editing, alignment or adjusted-base export controls. Terrain, textures and lighting are not reproduced.

Under **File > Preferences**, set **3D object models location** to the root of an existing Aligner-compatible model pack containing `manifest.json`; both applications may reference the same folder. No model pack or Aligner installation is required for Points. The viewer reads the models without modifying them; an absent, invalid or incompatible manifest falls back to Points. See [viewer licensing and model attribution](VIEWER-LICENSING.md).

### Send Base to Workflow

The standalone explorer's **Send Base to Workflow…** choices are deliberately limited to operations compatible with that source:

| Selected source | Available handoff |
|---|---|
| Individual export or export-folder entry with a galactic address | Replicate; Inspect or Repair |
| Recognizable export without a galactic address | Inspect or Repair only |
| Gamesave base (JSON or mapped native Steam copy) | Replicate; Archive or Shelve if eligible for that planetary-base workflow (native archive/shelve modifications export readable JSON only) |
| Configured archive or shelf catalog record | Replicate; Inspect or Repair; Restore (regular, non-experimental entries only) |
| Valid configured placeholder | Replicate; Inspect or Repair; Use as Shelving Placeholder |

For replication, choose Yes to use the same gamesave (its complete path is displayed), No to browse for a different JSON or native Steam copy, or Cancel to return to the viewer. For a standalone base choose the destination directly. The source is preselected by exact record path or export file. Native hand-offs revalidate the saved native data and the original private mapping; if either changes or the map no longer validates, reopen the explorer and select or create a compatible mapping. A different native destination requires its own validated mapping and metadata pair; the same native destination reuses the preview mapping and requires metadata. For archive/shelve the selected gamesave base is checked; for restore choose the destination JSON and then the original or another location. For a placeholder choose the gamesave JSON and the target bases, then the transmitted placeholder is preselected at shelving review if unchanged and still in the configured folder. Inspection opens the selected export directly. Files that have changed since browsing are rejected for handoff. All existing destination validation, ownership preservation, confirmation, and new-output requirements still apply. On Windows, sending a base brings the Replicator and its workflow dialogs to the foreground without closing the explorer or resetting its current view. Canceling the handoff returns focus to the open explorer. Report and bulk export operations remain their own folder/save workflows and are not individual-base handoffs.

The renderer runs offline in an isolated embedded Qt WebEngine companion process; it receives only preview data through local process communication and cannot write your base or gamesave. If it cannot start, the main wizard remains available.

## Optional companion app: NMS 3D Base Aligner (v1.6.0 and later)

The [No-Mans-Sky-3D-Base-Aligner](https://github.com/ebaleytherogue/No-Mans-Sky-3D-Base-Aligner) remains a separate application. Install neither, either, or both independently; no shared settings or runtime is required.

1. In the Replicator, open **File > Preferences**, set **Location of NMS 3D Base Aligner** to the extracted folder containing `NMS-Base-Aligner.exe` and `nms-base-handoff-v1.txt`, and save. This setting persists independently of **Remember browsed locations**. Clear it to disable hand-offs.
2. The intended compatible pairing is Replicator v1.6.0 and Aligner v1.4.0 or later builds supporting protocol v1. The exact marker text must be `NMS_BASE_HANDOFF_V1:aligner` beside the Aligner EXE and `NMS_BASE_HANDOFF_V1:replicator` beside the Replicator EXE. Older markerless builds are not compatible; the marker indicates capability, not authenticity or security.
3. Open any Replicator viewer, choose the desired base, and click **Send Base to NMS 3D Base Aligner**. Confirm Yes to open a new independent Aligner window in Single Base mode. The control is available only when the configured companion is compatible when opening the viewer. Reopen viewers after changing Preferences; compatibility is checked again before launch. The existing explorer-only **Send Base to Workflow** is unchanged.
4. The Replicator rechecks the exact displayed record and creates a unique full raw `.nmsbase` snapshot, including metadata, ownership, hidden logic and connections. Changed inputs are rejected; reopen the preview to refresh. The snapshot lives under the app-owned temporary `NMSBaseReplicator/hand-off` folder. Successful launches retain snapshots for startup/retry; startup cleanup removes only recognized snapshots older than seven days. Failed launches clean up their own snapshots. Save adjusted bases to a **new permanent file outside that temporary folder**. The Replicator does not delete user-saved adjusted bases.
5. After saving an adjusted base in the Aligner, use its optional Replicator hand-off. In a fresh Replicator GUI window, the received source is already selected: choose **Replicate a Base** (when the file has a galactic address), **Inspect or Repair Base File**, **Preview Base**, or **Cancel / Return to Workflows**. Replication still requires selecting the destination gamesave and destination base and confirming the normal export. Restore from a catalog requires its sidecar and is not offered for a standalone incoming file. No automatic import, replication, overwrite, or gamesave mutation occurs.

Windows GUI launch syntax (absolute paths, quoted when used in PowerShell):

```powershell
& "C:\Apps\NMS Base Replicator\NMS Base Replicator.exe" --source-base "C:\Bases\My adjusted base.nmsbase"
& "C:\Apps\NMS Base Aligner\NMS-Base-Aligner.exe" --open-base "C:\Bases\My base.nmsbase"
```

For a source checkout, `python wizard.py --source-base "C:\Bases\My adjusted base.nmsbase"` is equivalent to the Replicator GUI launch. This is distinct from the existing `main.py` batch replication CLI. A received base does not become a remembered input folder merely by being handed off. Both apps stay open; foreground activation is best-effort under Windows restrictions. A launched process is not confirmation of successful loading. All processing remains local and offline.

## Bulk base export

Open **Bulk Base Export** and choose a full NMSE gamesave JSON export. The same commands are available on the loaded base selection screens. Both commands use the full gamesave and process bases in their saved order.

- **Export All Bases as .nmsbase** opens a parent-folder browser, then lets you accept or edit the proposed `Exported_Bases_ALL_YYYY-MM-DD_HHMM` folder name.
- **Export Other Players' Bases as .nmsbase** opens a parent-folder browser. It excludes bases confirmed as yours and creates sibling `Exported_Bases_OTHER_PLAYERS_YYYY-MM-DD_HHMM` and `Exported_Bases_OWNERSHIP_UNKNOWN_YYYY-MM-DD_HHMM` folders for categories with qualifying records.

With **Remember browsed locations** enabled, the destination browser can start in the most recent input directory. Folder timestamps use local time. Repeated folder or base names receive numbered suffixes. Each created folder includes an `Export_Manifest.md` with per-base outcomes and any retained owner identifiers. Export completion screens offer **Open destination folder in File Explorer** for each output location.

### Ownership controls

**Exclude Bases Ownership Information from Export** is off by default. Enable it on the replication review, bulk export, or archive action screen to strip the owner record, last-editor identifiers, and platform token from exported `.nmsbase` files.

- With both subordinate boxes clear, all exported base records are stripped.
- **Keep my ownership information in my exported bases** preserves ownership only on bases the Replicator can identify as yours. It strips bases with uncertain ownership as well as other players’ bases.
- **Remove other players’ ownership information** on its own strips only records identified as other players’ bases. It preserves ownership on ambiguous records. When both boxes are checked, only confirmed ownership by you is preserved.
- On the replication workflow, **Replace other players' ownership information with my ownership information** is available when the current player can be identified reliably. It applies only when the destination is confirmed as another player's base, and copies the current player's `Owner` block plus available last-editor and platform fields into the companion `.nmsbase`. This option is mutually exclusive with ownership exclusion.

On the replication workflow, **Choose bases** displays the source and destination `Owner` blocks, and **Review and export** displays the current-player ownership values used for replacement. Bulk export classifies each base using the original gamesave data. The replication gamesave retains the destination slot's owner, address, position, and orientation under every export setting. Only its `Objects` array is replaced, so visiting the same site loads the new construction.

Use **Strip Ownership from Base Exports** to remove ownership from existing `.nmsbase` files in a selected folder. **Include sub-folders** starts unchecked. Review the folder and file count at the **Are you sure?** prompt. This operation rewrites qualifying base exports in place and reports any unreadable or invalid files. It skips linked files and folders and leaves gamesave JSON and sidecars alone.

### Base ownership report

On **Choose a workflow**, select **Base Ownership Report Generator** and choose your exports folder. On the next screen, check **Include sub-folders** to scan every accessible level beneath the selected folder; it starts unchecked for a top-level-only report. You can change folders, cancel, or select **Generate report**. The report reads regular `.nmsbase` files, skips links and Windows directory junctions, and leaves the exports untouched. A progress display shows the scan and the number of files processed. One consolidated `Base Ownership_[foldername]_[YYYY-MM-DD_HHMM].csv` is saved in the originally selected folder using local time. A repeat within the same minute adds a numbered suffix. With **Remember browsed locations** enabled, the next report browser starts in the last folder you selected. The completion screen shows the number of cataloged files, folders containing exports, successfully parsed rows, rows with issues, and whether sub-folders were included. Inaccessible paths are explicitly listed if the scan is incomplete; if no accessible exports are found, no CSV is created. Open the CSV or its folder from the completion screen.

Each export gets one row, even if filenames are identical in different folders. Rows are sorted by the saved base name, ignoring case, with unnamed or unreadable exports at the end and the source filename and folder breaking ties. The **Base part count** immediately follows the base type and counts saved `Objects` entries, not the game's construction-limit accounting. **Source foldername** immediately follows the filename and contains the full absolute directory path (including the drive letter on local Windows drives). **Source file last modified** shows the filesystem modification time in local time (`YYYY-MM-DD HH:MM:SS`), distinct from the in-game base update timestamp. Unreadable or invalid exports retain their source filename and folder and the modification time when available; unavailable counts remain blank. The report places the owner username immediately before the owner user ID and retains all base-level `Owner` fields (including `TS`), the full raw owner object, last-editor fields, and base platform token. **Complete owner record** means the five known owner fields have populated values. **Partial ownership metadata** and **No populated ownership metadata** describe what is present in the file. **Unknown** is used when the file cannot be read or parsed. The final **Parsing status** column immediately follows **Forward Z**; the existing error description remains available. Parsing diagnostics cover the export structure and reported metadata. Use **Inspect or Repair Base File** for construction integrity checks.

Location columns contain the raw address, signed galactic voxels, system and planet indices, hexadecimal portal glyphs, signal booster coordinates, and the base's saved `Position` and `Forward` components. Galaxy names come from a bundled lookup keyed by zero-based `RealityIndex`. The report uses an explicit valid galaxy index when present and flags a conflict with the packed value. Missing location data stays blank. The export provides no reliable system or planet name lookup, and decoded portal glyphs reflect the stored address without checking whether an in-game portal will accept them. [NMSE coordinate reference](https://github.com/vectorcmdr/NMSE/blob/main/Core/Utilities/CoordinateHelper.cs) · [Galaxy name reference](https://github.com/vectorcmdr/NMSE/blob/main/Data/GalaxyDatabase.cs)

The report uses UTF-8 CSV with a byte order mark. CSV has no column types, and quoting alone cannot prevent Excel from rounding long IDs, dropping leading zeroes, or interpreting text as formulas. The report adds a leading apostrophe to nonempty identifiers, raw addresses, portal codes, and text that could be interpreted as a formula. Some viewers display the apostrophe literally. For reliable spreadsheet imports, use **Data → From Text/CSV** in Excel and set identifier and code columns to **Text** before loading. CSV readers can remove one protective apostrophe from an encoded value after parsing. Keep that protection when sharing a CSV for spreadsheet use. The report includes account identifiers and base locations, so review it before sharing.

### Gamesave base report

On **Choose a workflow**, select **Gamesave Base Report Generator** and choose an NMSE gamesave JSON export. It reads the selected file without changing it and writes `My_Bases_Detail_[gamesave filename]_[YYYY-MM-DD_HHMM].csv` and `My_Bases_Summary_[gamesave filename]_[YYYY-MM-DD_HHMM].md` to the **Gamesave Base Report output folder** set in **File → Preferences**. When no report folder has been chosen, it defaults to the configured gamesave files location; if none is configured, it uses the selected gamesave's folder. The report output folder is created when needed. If either filename already exists, the same numbered suffix is added to both files to keep the report pair matched. The completion page offers both reports and the output folder.

The CSV and summary carry forward the Base Reports analysis: player-facing bases from `BaseContext`, base-name sorting, ownership-aware filtering, part counts, base type and biome, raw and decoded galactic location, portal glyphs, matching teleporter details, planetary coordinates, timestamps, duplicate-name findings, and coverage checks. Teleporter records are supplemental; the base list is taken from the authoritative player-facing section. Owner UID, LID, username, platform, and timestamp are included as text. The summary is Markdown-formatted plain text and reports the number of rows, part totals, galaxy and type distribution, filtered records, and items to review.

### Duplicate Base Detection and Repair

Choose **Duplicate Base Detection and Repair** on the first screen, select a full gamesave JSON, and click **Analyze gamesave**. The analysis checks `PersistentPlayerBases` separately within `BaseContext` and `ExpeditionContext`; it never compares rows across those two contexts. Findings distinguish exact duplicate records, differing revisions at the same exact location and owner, location conflicts, ownership conflicts, and repeated names without stronger identity evidence. Names and teleporter endpoints alone never establish duplicates.

Review eligible `BaseContext` findings and select a record to keep. **Select all recommended** applies the suggested keeper to eligible groups for review; **Create repaired copy** still requires a separate confirmation. `ExpeditionContext` findings and ownership/location conflicts are read-only. The app normalizes integer and hexadecimal galactic-address encodings and requires exact numeric position values for identity; approximate proximity is not enough to remove a record. Timestamp and construction completeness inform suggestions but do not decide removals automatically.

The source file is never overwritten. The repair rechecks its SHA-256 before editing, removes only approved array entries from a copy, verifies all other JSON values and all teleporter endpoint arrays are unchanged, and writes a repaired JSON plus a JSON archive of removed records. Analysis also writes a CSV detail report and a Markdown summary. All four files use new timestamped names and are written to **Duplicate Base Repair output folder** in Preferences; when blank, the selected gamesave's folder is used. See [NMS_Base_Metadata_Reference.md](NMS_Base_Metadata_Reference.md) for matching details and the save-file discovery results.

### Inspect, repair, and edit base types

**Inspect or Repair Base File** reports JSON and base structure problems such as duplicate keys, missing location fields, or invalid object vectors. The optional repair writes a new `.nmsbase` copy. It can remove a UTF-8 byte order mark and normalize a recognized legacy string-valued `BaseType`. Missing coordinates, damaged objects, and ambiguous JSON require manual review. The original file and any sidecars stay in place.

The inspector displays the current type and offers **Modify Base Type** with alternative `BaseType.PersistentBaseTypes` values and an experimental-use warning. The same control appears when you select a single base and choose **Archive a copy and leave bases in the gamesave**. A type change updates the copied record’s type field. It does not convert geometry, position, or game-specific metadata to the new type. Experimental archive copies appear in the catalog for identification and are excluded from the Replicator’s restore workflow. The picker includes the seven documented [MBINCompiler enum values](https://monkeyman192.github.io/MBINCompiler/classes/gc/GcPersistentBaseTypes/) plus `PlayerSpaceBase`, `PlayerShipBase`, and `UITempShipBase`.

### File preferences

Use **File → Preferences** to set the folders for `Archived_Bases`, `Shelved_Bases`, `Placeholder_Bases`, gamesave JSON files, **Native NMS Gamesaves**, the **Gamesave Base Report output folder**, and the **Duplicate Base Repair output folder**. Set **Native NMS Gamesaves** to your disposable native Steam `.hg` copies; it is independent of the existing **Gamesave files location** for JSON. Choose JSON or native input before browsing to start in the matching folder. A blank or unavailable native location uses the normal file-dialog default; the app does not automatically discover live saves. The report output folder remains the destination for generated reports until you change it in Preferences. **Remember browsed locations** is on by default and lets relevant folder choices update the saved paths, with native and JSON locations updated independently. Turn it off to keep your presets. **Remember window location** is off by default and can restore the last saved main window position when the app opens. It also remembers the Preferences window's separate location across openings and sessions, even when you close Preferences with Cancel or the title-bar X; canceling still discards any unsaved settings edits. When location remembering is off or the saved Preferences location is no longer reachable, Preferences opens centered over the main window within the available monitor area. Window sizing is unchanged.

## Prepare your exports

1. Claim the destination base in-game if needed, save, and exit the game. Back up the entire save folder.
2. In NMSE, open the destination save and use **Tools → Export JSON** to create a full gamesave export. It must already contain the destination planetary base.
3. If the source base is in that export, reuse the same JSON. Otherwise, in some other gamesave file, export its full gamesave as a separate JSON file or export the source base as a raw `.nmsbase` file.

## Install the Windows portable app

1. Find the Windows x64 portable ZIP for the build you want to use. **Check the 'Releases' option at https://github.com/ebaleytherogue/No-Mans-Sky-Base-Replicator/releases.** The Python source is available in this repository.
2. Right-click the portable ZIP in File Explorer, select **Extract All**, and choose a folder you can write to.
3. Open the extracted **NMS Base Replicator** folder and double-click **NMS Base Replicator.exe**. Keep `_internal` beside the executable. The ZIP includes the runtime, so the wizard needs no installer or separate Python installation.

The portable folder also includes a quick-start guide and a **Python Examples** folder with optional command-line examples.

## Use the Windows wizard

1. On **Choose a Workflow**, click **Replicate a Base** to open the four-step replication wizard. On **Choose replication method**, select one of the following and click **Next**.

   | Workflow | Files to choose |
   | --- | --- |
   | **One gamesave JSON** | One full JSON export containing two distinct bases. |
   | **Two gamesave JSON files** | Separate full JSON exports for the source and destination. |
   | **Source .nmsbase and destination gamesave JSON** | One raw source base export and one full destination JSON export. |

2. On **Choose input files**, click **Browse…** for each requested file, then click **Load bases**.
3. On **Choose bases**, select the source construction and the destination to replace. The **Source Base Info** and **Destination Base Info** boxes display each selected base's complete `Owner` block. For a `.nmsbase` source, the wizard displays it automatically. Use the names, object counts, and addresses to distinguish similarly named bases. Click **Review**.
4. On **Review and export**, check the source count, the destination address, and how many destination objects will be replaced. **Current Player Info** shows the ownership values available for replacement. The replacement option applies only to a destination identified as another player's base. Click **Choose output and export**, then save under a new `.json` filename.
5. **Export complete** displays the two output paths. For example, choosing `replicated-base.json` creates that full destination gamesave and a matching `replicated-base.nmsbase` for the selected destination base. If either filename is in use, the wizard identifies the conflicting file and lets you retry with a new name. Existing files are protected.

## Archive, Shelve, and Restore

Open **Archive, Shelve, and Restore** and select a full NMSE gamesave JSON export. The wizard defaults to `Archived_Bases` and `Shelved_Bases` under Documents and remembers folder changes. Choose **Archive or Shelve**, then check planetary bases individually or use a case-insensitive name pattern such as `*001-*` and click **Select Matches**. **Clear Filter** shows every row and keeps the selection. **Clear Current Selections** also clears checked rows hidden by the filter.

- **Archive a copy and leave bases in the gamesave** saves the complete selected base records in `Archived_Bases`. This action produces only backup files.
- **Archive and remove bases from the exported gamesave** verifies the backups in `Archived_Bases` before writing a new JSON with those base records removed.
- **Shelve bases and replace construction with a placeholder** verifies the original records in `Shelved_Bases` before writing a new JSON. Choose construction from the configured `Placeholder_Bases` folder or from an existing, unselected planetary base in the loaded gamesave. The chosen base supplies construction only; each shelved target keeps its name, owner, location, and other metadata. The placeholder source remains unchanged, and a selected shelving target cannot also be the source.

### Configure placeholder files

If no usable placeholder folder is defined, the shelving workflow explains how to set one in Preferences. Saving Preferences returns to the shelving choices; canceling Preferences leaves those choices available so you can instead select an existing gamesave base or cancel shelving.

Create `Placeholder_Bases` beside the portable EXE or beside `wizard.py` when running from source, or select a different folder in **File → Preferences**. Extract the three files from [Base_Replicator_Base_Templates.zip](Base_Replicator_Base_Templates.zip) into that folder.

1. `1_Floor_Plus_Teleporter.nmsbase`
2. `2_Minimal_Shelter_Teleporter.nmsbase`
3. `3_Underwater_Hab_w_Short-Range_Teleporter_to_Higher_Ground.nmsbase`

You can use any number of raw NMSE planetary `.nmsbase` exports in the folder, including files without numeric prefixes. The wizard lists valid files alphabetically by filename and shows each filename in the picker. Each file must contain exactly one Base Computer and valid object IDs and placement vectors. Invalid files are skipped and reported while valid files remain available. When there are no valid files, choosing folder-based placeholders opens Preferences so you can select a folder with at least one valid base. Canceling Preferences explains this requirement and returns you to the shelving choices, where you can choose a base from the loaded gamesave or cancel shelving. An existing planetary base in the loaded gamesave can also supply placeholder construction and must meet the same validation checks. Archive and restore are available independently of the placeholder files.

### Restore a stored base

Choose **Restore** to scan the configured archive and shelf folders. Keep each raw `.nmsbase` with its matching `.archive.json` catalog file. The catalog can show multiple versions and accepts wildcard filters for the base name, address, action, date, or source filename.

- **Restore to original location** looks for the saved galactic address and position, checks the base identity, and stops if the match is conflicting or ambiguous. It replaces only construction at a matching base. If the site is vacant, it reinserts the complete stored record into its original base list when the record still contains ownership. Use an existing base slot to restore construction from a stripped backup.
- **Restore to another location** uses an existing planetary base you select. The wizard verifies a complete backup of that destination in `Shelved_Bases` before writing the new JSON. The destination keeps its identity and location, and the stored source entry stays available.
- If an original-location restore replaces different construction, the wizard verifies a complete backup of the existing base before writing the new JSON. For an archived entry, that backup goes to `Shelved_Bases`. For a shelf entry returning to its original site, it goes to `Exported_Bases`, a folder beside `Shelved_Bases`. After verifying the output JSON, the wizard copies and verifies the restored shelf pair in `Exported_Bases` before removing the pair from the shelf.

Archive-and-remove, shelving, and restore produce a new timestamped gamesave JSON in the folder you choose. The input export remains available. Terrain data already present in the input stays in the new JSON. For a separate terrain backup, keep the full NMSE export and any terrain sidecars.

## Import and verify in NMSE

1. With the game closed and your backup available, open the destination save in NMSE. Use **Tools → Import JSON** with the generated full gamesave JSON. Review the destination base and its location before saving the result.
2. If you use the base-only output instead, select the existing destination base in NMSE and choose **Import**. The `.nmsbase` import route still needs in-game verification.
3. Load the game and visit the destination before committing to the result. Check the Base Computer, part placement, and connections.

The Replicator copies object data as-is. It applies no translation, rotation, height correction, or terrain edits. The same geometry can appear buried or floating on different terrain. The app works on exported files. Replication, shelving, and restoration are intended for planetary bases. The experimental type editor supports additional type values in standalone exports.


## Python command line

The command line supports `list`, `replicate`, and duplicate-base `analyze` / `repair` with Python 3.10 or later and the standard library. Use the wizard for archive, shelving, restoration, and placeholder selection. See the [macOS and Linux guide](No-Mans-Sky-Base-Replicator_About_Mac_and_Linux.md) for platform details. Run these commands from the folder containing `main.py`.

From this project folder:

```powershell
python main.py list "C:\Saves\original.json"
python main.py list "C:\Saves\destination.json"
python main.py duplicates analyze "C:\Saves\destination.json"
```

Repair requires explicit `GROUP=INDEX` keeper decisions from an analysis. Repeat `--keep` for each group being approved:

```powershell
python main.py duplicates repair "C:\Saves\destination.json" --keep A1B2C3D4E5=12 --output-dir "C:\Saves\Duplicate_Reports"
```

Use the displayed 1-based base number or an exact unique base name:

```powershell
python main.py replicate --source "C:\Saves\original.json" --source-base 1 --destination "C:\Saves\destination.json" --destination-base 2 --output-prefix "C:\Saves\replicated-base"
```

If the source is a raw `.nmsbase`, **omit** `--source-base`:

```powershell
python main.py replicate --source "C:\Saves\building.nmsbase" --destination "C:\Saves\destination.json" --destination-base "New Planet Base" --output-prefix "C:\Saves\replicated-base"
```

For a same-save copy, pass the same JSON path to both arguments and choose two distinct bases. To run the repository tests:

```powershell
python -m unittest discover -s tests -v
```

[AI Disclosure](AI_Disclosure.md)
