## No Man's Sky Base Replicator v1.6.0

This release introduces optional companion hand-offs between the independent Replicator and NMS 3D Base Aligner. Neither application requires the other.

### Send a Base to the Aligner

- Configure **Location of NMS 3D Base Aligner** in Preferences. The portable companion must have the compatible v1 capability marker beside its executable; older markerless releases are intentionally rejected.
- Send the selected construction from any 3D viewer, including replication, inspection, archive, shelf, placeholder and duplicate-record previews. Confirm the send and open an independent Aligner window without changing the current Replicator workflow.
- The hand-off uses a unique, complete raw base snapshot, not simplified viewer geometry. Owner and location metadata, electrical logic, and connections are retained. If the original selected record changes, reopen the preview rather than sending stale data.

### Receive an Adjusted Base from the Aligner

- The companion can open a new Replicator GUI window with a saved adjusted .nmsbase as its source. Choose a compatible replication or inspection workflow, preview the base, or return to the normal workflow screen.
- A destination gamesave and base must still be explicitly selected before replication. The usual review and copy-only exports remain in place.

### Independent, Offline Operation

No new runtime dependencies, shared settings, network connection or automatic import are required. The sender stays open. Temporary snapshots are retained for startup and retry and are cleaned conservatively after seven days; save edited exports to a new permanent location outside the temporary folder. The existing explorer-to-workflow hand-off and GPU viewer remain available.

### Pre-release Verification (Development Status)

The Python suite completed 80 tests (79 passed, one skipped because directory symlink creation was unavailable), including the companion protocol, incoming workflow selection, exact snapshots, stale-record rejection, launch failures, and cleanup boundaries. Both existing JavaScript renderer harnesses passed. Real Qt WebEngine smoke testing terminated before the viewer reported ready; a standalone Qt WebEngine test without Replicator imports reproduced Windows exception 0x80000003. The compatible Aligner v1.4.0 portable executable and marker were verified locally, but the interactive two-application round trip, actual foreground behavior, and physical viewer rendering remain desktop acceptance tests.

The Windows x64 Replicator v1.6.0 portable build completed successfully; the executable version fields and adjacent protocol marker were verified, and the ZIP passed archive integrity and embedded marker validation.
