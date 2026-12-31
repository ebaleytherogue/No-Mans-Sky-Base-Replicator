# Repository Instructions

## Change log and release notes maintenance

- Whenever you implement an authorized, user-facing change in this repository, update `ChangeLog.md` in the same task.
- Add a concise, copy-ready entry under `## [Unreleased]`, using the relevant `Added`, `Changed`, `Fixed`, or `Removed` subsection. Create a subsection only when it is needed.
- Do not wait for a commit, tag, or push to record the change.
- Skip discussion-only work and changes the user explicitly asks to leave out of the change log.
- Keep a copy-ready Markdown release note in `Release_Notes/`, named `NMS Base Replicator_Release_vX.Y.Z_Release_Notes.md`, for the intended release. Update the existing draft for subsequent user-facing changes, without inventing release dates or incrementing versions without authorization. Retain published notes; do not rewrite them without authorization.
- Keep `Release_Notes/` tracked in Git and excluded from the portable Windows folder and ZIP. Do not commit, push, publish or make other online GitHub changes without the user's explicit permission.

## Testing and validation

- After functional changes and each successful Windows build, run the complete source suite with `test-windows.ps1 -Version vX.Y.Z` from the repository root, using the same target version and Python interpreter as the build (repository `.venv` by default). The runner executes Python unittest discovery and both JavaScript renderer tests. A targeted run does not replace the full suite.
- Add regression tests as appropriate. Retain test sources, runner and testing documentation in Git; exclude generated results and developer testing infrastructure from the portable application and ZIP.
- Review the entire report, including warnings, failures and skips. Record test counts and limitations; never claim skipped tests passed. Retain all generated reports (including failed ones) under `Test_Results/vX.Y.Z/`, excluded from Git. Do not delete historical reports without permission. See `TESTING.md`.
- Source tests do not validate the frozen EXE. After a build also verify embedded version and package contents, and perform appropriate packaged startup and manual acceptance checks subject to authorization. Developer-only documentation changes do not require application testing.

## Native gamesave development and validation

- Keep the existing JSON and `.nmsbase` workflows independent of native support. Preserve the existing MIT license and do not bundle unlicensed mappings or game-derived material.
- Do not read live saves during automated tests. Use synthetic fixtures and explicitly authorized disposable copies outside Git for interoperability checks.
- Keep native encoding and modification disabled until the gates documented in `NATIVE-GAMESAVE.md` are satisfied. No direct live writing without explicit authorization and tested recovery.
