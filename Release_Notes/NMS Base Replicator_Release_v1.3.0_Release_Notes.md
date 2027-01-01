## No Man’s Sky Base Replicator v1.3.0

This release introduces a redesigned Windows application interface, making the Replicator easier to navigate as it continues to evolve into a comprehensive base management utility. All existing workflows are now accessible directly from a centralized launch screen.

### Redesigned Workflow Selection Screen

- The opening **Choose a Workflow** screen now presents all eight available workflows as consistently sized, dedicated buttons, giving each operation equal prominence.
- **Replicate a Base** is now a dedicated workflow, alongside the existing archive, shelving, restoration, export, repair, ownership, and reporting tools.
- Removed the **1 of 4** designation and **Next** button from the launch screen. Selecting a workflow button immediately opens the corresponding operation.

![NMS Base Replicator v1.3.0 — New Workflow Selection Screen](../NMS%20Base%20Replicator_Launch_Screen_v1.3.0_%202026-12-25%20221747.png)

### Improved Base Replication Workflow

- Selecting **Replicate a Base** launches the familiar four-step replication wizard, beginning with a dedicated **Choose replication method** screen.
- All three existing replication methods remain available: one gamesave JSON, two gamesave JSON files, or a source `.nmsbase` and destination gamesave JSON.
- Page numbering and the **Next** button are now confined to the replication wizard where appropriate. The remaining steps for choosing files, selecting bases, and reviewing and exporting the replacement construction remain unchanged.

### Improved Workflow Navigation

- Added clearer navigation back to the main workflow selection screen, including **Return to Workflows** buttons on completion screens.
- Removed redundant Back buttons from the **Duplicate Base Detection and Repair** workflow.
- Improved error recovery in the **Gamesave Base Report Generator** so that a gamesave that cannot be read no longer leaves the user stranded on its loading screen.
- The existing **File > Preferences** menu remains available.

### Documentation

- Updated the Windows usage instructions to reflect the new launch screen and replication wizard navigation.

### Backward Compatibility

This release changes the application's interface and navigation, not how its base management functions operate. Replication continues to preserve the destination base's location and ownership information, and all existing export, archive, shelving, restoration, ownership, reporting, and duplicate-base repair functionality remains available.

**Verification:** All 54 automated tests passed, including six new workflow navigation tests and a complete replication and export test that verified preservation of the destination base's location and ownership metadata.
