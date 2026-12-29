## No Man's Sky Base Replicator v1.6.2

This release enhances the Base Ownership Report Generator, making it a more comprehensive inventory of exported bases across folders, and improves Preferences window positioning.

### Include Sub-folders

- After choosing a source folder, optionally select **Include sub-folders** to catalog exports at every accessible level. The option starts unchecked, preserving the previous top-level-only behavior.
- One consolidated CSV is written to the originally selected folder. Identically named files in different folders are cataloged separately; linked files and folders, including Windows directory junctions, are skipped.
- Existing base exports remain untouched, and earlier reports are never overwritten.

### Enhanced CSV Report

- **Base part count** immediately follows the base type and reports the number of saved object entries, not a construction-limit capacity measure.
- **Source foldername** immediately follows **Source filename** and includes the full absolute directory path, including the drive letter for local Windows drives.
- **Source file last modified** shows the local filesystem modification date and time, separately from the base's in-game update timestamp.
- **Owner username** now appears immediately before **Owner user ID**, and **Parsing status** is the final column, immediately after **Forward Z**. Existing metadata and error descriptions remain available.

### Improved Reporting Workflow

- A progress display shows folder scanning and file processing while the report is generated.
- The completion screen summarizes files cataloged, folders containing exports, successfully parsed rows, rows with issues and the selected scan scope. Open the CSV or its folder directly from the screen.
- If individual sub-folders or entries cannot be accessed, the report continues with the accessible exports and explicitly lists the skipped paths at completion. If no accessible exports are found, no CSV is generated.

### Remember Preferences Window Location

- **Remember window location** now also remembers where the Preferences window was last positioned, independently of the main application window and across sessions. The position is retained whether Preferences is closed with Save, Cancel, or the title-bar X.
- With the option disabled, or when the saved location is no longer reachable (for example, after disconnecting a monitor), Preferences opens centered over the main application window, within the available monitor area. Window sizing is unchanged.

No new runtime dependencies are required. The application continues to operate offline.
