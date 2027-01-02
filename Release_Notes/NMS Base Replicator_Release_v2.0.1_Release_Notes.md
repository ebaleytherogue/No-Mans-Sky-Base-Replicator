## No Man's Sky Base Replicator v2.0.1

**Gamesave Base Report Generator hotfix**

- Corrected an issue introduced in v2.0.0 in which clicking **Generate Reports** after selecting a gamesave and viewing the total saved base-part count did not produce the detailed CSV or Markdown summary.
- Restored report generation and progress updates for both gamesave JSON exports and mapped native Steam `.hg` copies. Reports continue to use the configured output folder or the existing fallback location; the original gamesave is not modified.
- If report generation fails, the application now displays the error and allows the user to retry instead of silently failing.

This is a maintenance release. No changes to native save encoding or modification capabilities are included.

**Source validation:** 135 Python tests passed, one optional directory-symlink test was skipped because Windows symlinks were unavailable, and both JavaScript renderer suites passed. New regression tests invoke the actual Generate Reports button for JSON and synthetic mapped native input, verify both report files and source preservation, and confirm that unexpected errors are visible and retryable. Portable EXE build and manual acceptance remain separate validation steps.
