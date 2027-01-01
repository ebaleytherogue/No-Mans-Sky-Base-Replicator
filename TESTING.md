# Automated testing

This development infrastructure is for maintainers, not users of the portable application.

## Run the complete Windows source test suite

From PowerShell at the repository root:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\test-windows.ps1 -Version v2.0.0
```

Substitute the intended release version, exactly as supplied to `build-windows.ps1`. Unlike the Audiobook application, the Replicator does not have a source `APP_VERSION` constant; the version labels the test report, not a detected executable version. The runner works with Windows PowerShell 5.1 and PowerShell 7 and defaults to the repository's `.venv\Scripts\python.exe` (activation not required) and `node.exe` on PATH. Install the Windows requirements in the environment and use an interactive desktop session with Tk and Qt WebEngine available. Node.js is a development prerequisite, not a portable app dependency.

To select different executables:

```powershell
.\test-windows.ps1 -Version v2.0.0 -Python 'C:\Tools\python.exe' -Node 'C:\Tools\node.exe'
```

The full routine runs Python unittest discovery with verbose results, `tests/test_preview_renderer.cjs`, and `tests/test_preview_gpu.cjs`. It uses synthetic test data, not live gamesaves or private interoperability fixtures. Native manual testing is governed by [NATIVE-GAMESAVE.md](NATIVE-GAMESAVE.md).

## Targeted Python tests

```powershell
.\test-windows.ps1 -Version v2.0.0 -TestModule test_native_base_edit
```

This runs only the named Python test module; it does not run the JavaScript suites and does not replace full validation. An unknown module or zero discovered tests fails. To run the Python suite directly on any supported development platform without automatic report retention, use `python -m unittest discover -s tests -v`.

## Report retention and interpretation

Each run creates a new UTF-8 report under `Test_Results/vX.Y.Z/`, named `Test_Results_vX.Y.Z_YYYYMMDD_HHMMSS_mmm.txt`. Local timestamps include milliseconds. `Latest.txt` is a convenience copy of the latest completed run, including targeted, incomplete and failed runs. Keep historical reports; do not delete them without permission.

Reports stream to the console and file and record the supplied version, machine, start and end times, Git commit/working tree, scope, Python and Node paths and versions, individual test results and final outcome. Uncommitted changes are identified by status, not by the commit ID alone. The directory-symlink test may be skipped on Windows without symlink privileges; this limitation is reported. Missing Tk or Qt coverage is incomplete, not a pass.

| Exit code | Meaning |
| --- | --- |
| 0 | Requested tests passed; optional directory-symlink coverage may have been skipped. |
| 1 | Failed test, no tests discovered, missing tool or runner error. |
| 2 | Tests that ran passed, but required coverage is incomplete. |

Check `$LASTEXITCODE` immediately after running the script, and review the actual report and skipped tests.

## Before and after building

Run the full suite after functional changes and again after every successful Windows build, using the same Python environment and release version. The build script does not run the tests automatically. Also verify the portable EXE's embedded version, package contents and startup, and perform applicable manual viewer and native-save acceptance tests in [BUILD-WINDOWS.md](BUILD-WINDOWS.md) and [NATIVE-GAMESAVE.md](NATIVE-GAMESAVE.md). The JavaScript harness tests renderer logic, not actual hardware acceleration. The separate Qt smoke scripts `tests/preview_gui_smoke.py` and `tests/preview_gpu_smoke.py` open windows and should be run on an appropriate desktop when needed.

The test runner, tests and this guide belong in Git. Generated reports and caches do not. Release notes live in the tracked `Release_Notes/` directory. Neither that directory nor the test infrastructure belongs in the portable Windows application or ZIP.
