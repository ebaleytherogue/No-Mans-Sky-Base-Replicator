# Build a Windows x64 portable release

Open Windows PowerShell or PowerShell 7 and switch to the Replicator repository.

```powershell
Set-Location -LiteralPath 'G:\Code_Repositories\No-Mans-Sky-Base-Replicator'
```

If your checkout is in a different folder, substitute its path. Run the remaining commands from that folder.

## 1. Decide whether to set up .venv

**Already have a working `.venv` with the current build dependencies (including PySide6 / Qt WebEngine)? Skip to step 2.** The environment persists after you close PowerShell or restart Windows. The build script uses it automatically, so activation is optional. If upgrading an earlier Replicator build, install the updated requirements first; the 3D viewer adds the Qt runtime.

- **First build, or no `.venv` folder.** Install Windows x64 Python 3.14 with Tcl/Tk, then create the environment.

  ```powershell
  py -3.14 -m venv .venv
  ```

  If `py` is unavailable, run the installed x64 Python 3.14 executable with `-m venv .venv`. Once the environment is created, install the dependencies using the command below.

- **Existing `.venv` with missing or outdated build dependencies.** Keep the environment and run the install command below. Run it again when `requirements-windows.txt` changes or the build reports missing dependencies.

  ```powershell
  & .\.venv\Scripts\python.exe -m pip install -r .\requirements-windows.txt
  ```

If `.venv` points to a removed Python installation or the build reports the wrong architecture, move the old folder aside and follow the first-build steps.

## 2. Build the portable ZIP

From the repository root, set the execution policy for the current PowerShell session before running the build. Run both commands in the same window and substitute your release version. The policy expires when you close the session.

```powershell
Set-Location -LiteralPath 'G:\Code_Repositories\No-Mans-Sky-Base-Replicator'
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\build-windows.ps1 -Version vx.x.x
```

The script uses `.venv\Scripts\python.exe` without activation. To use another prepared Windows x64 environment, pass `-Python 'C:\path\to\python.exe'`.

Use three numeric version components, each from 0 to 65535, with an optional leading `v`. The example builds `dist\NMS-Base-Replicator-Windows-x64-Portable_v1.2.3.zip` and stamps the EXE's File version and Product version as `1.2.3`. A repeat build replaces the portable folder and any ZIP with the same version.

Extract the ZIP into a fresh folder. Open `NMS Base Replicator` and check for the EXE, `_internal`, `Placeholder_Bases` with the bundled `.nmsbase` templates, `Python Examples`, `LICENSE`, and `Windows-Quick-Start.md`. Right-click the extracted EXE, select **Properties → Details**, and check both version fields. Launch the extracted EXE and confirm that the wizard opens.

For viewer verification, select Browse and Preview Bases with a test export, check Points without a model pack, configure a compatible models folder and check Shapes, open a second independent preview, close it, and confirm the original workflow selections are unchanged. With the explorer covering the main window, send a base to a workflow requiring a destination chooser: verify that the Replicator and chooser come to the foreground, cancel and check that the explorer returns to the foreground with the same selection and camera view, then repeat and complete the handoff. Inspect the portable distribution for the Qt WebEngine process/resources, `_internal/base_preview.html`, `_internal/preview_gpu.js` and `VIEWER-LICENSING.md`. The Qt dependency increases distribution size; model packs are not bundled. The native WebGL 2 rendering code ships locally with the viewer; no additional packages, CDN or internet connection are needed for it.

The optional source-level smoke test is `& .\.venv\Scripts\python.exe .\tests\preview_gui_smoke.py`. It opens two independent preview windows with synthetic construction data. Run the complete source test suite before building and again after every successful build with `.\test-windows.ps1 -Version vx.x.x`, using the same version and Python interpreter as the build. Results are retained in `Test_Results/vX.Y.Z/`; see [TESTING.md](TESTING.md). Node.js is needed only for the JavaScript development tests. Verify the portable folder and ZIP do not contain `Release_Notes`, `Test_Results`, `test-windows.ps1`, or `TESTING.md`. Release notes remain tracked in Git under `Release_Notes/`. The package includes the notices supplied by the installed Qt binding packages under `ThirdPartyLicenses`; review the full applicable Qt and Chromium redistribution requirements before a public release.

## 3. GPU acceptance test (v1.5.0 and later)

On a normal Windows desktop with current graphics drivers, run the source pixel test before release:

```powershell
& .\.venv\Scripts\python.exe .\tests\preview_gpu_smoke.py
```

The test opens Qt WebEngine, compiles the actual shader, renders a synthetic triangle, reads one pixel, and checks that the submitted geometry is visible. A software WebGL result can establish shader correctness but not hardware performance.

Build the v1.5.0 portable release with ` .\build-windows.ps1 -Version v1.5.0` and test the extracted executable. In the viewer, select the same large modeled base in both renderer modes. Record the backend and graphics adapter, then run the three-second benchmark in Automatic and Canvas (compatibility) at the same window size and camera settings. Repeat with Low and Balanced GPU resolution on slower hardware. Test orbit/pan/zoom, points and missing models, scaled/rotated parts, wiring/logic filters, selection/search, elevation highlights, reference planes, and handoff. Confirm that the viewer remains read-only. Windows/Qt may select a different adapter than the physical discrete GPU; the viewer requests high performance but does not force a particular GPU.

## 4. Companion hand-off acceptance test (v1.6.0 and later)

Build with ` .\build-windows.ps1 -Version v1.6.0`. The portable folder and ZIP must include `nms-base-handoff-v1.txt` beside `NMS Base Replicator.exe`, containing exactly `NMS_BASE_HANDOFF_V1:replicator` (surrounding whitespace ignored). The build generates and verifies the marker after PyInstaller finishes. In the companion Aligner v1.4.0 protocol build, check for `NMS-Base-Aligner.exe` and the corresponding marker ending in `:aligner`.

On a normal Windows desktop, configure each companion folder and test both directions with paths containing spaces and Unicode, including a round trip. Send a gamesave, file, stored and placeholder base, including from non-explorer viewers. Compare complete records, including ownership, location and hidden objects. Confirm old markerless or missing companions are rejected, clear Preferences and reopen a viewer to check the button is absent, and cancel a send to verify selections and camera are unchanged. Verify already-open windows remain intact and the new child appears in front when permitted. Save adjusted bases outside the temporary hand-off folder; verify the new Replicator window offers only eligible operations and requires an explicit destination. Never use a live save for acceptance testing; use backed-up exports. Test the normal explorer hand-off as well.

For v2.0.0, configure different existing directories for **Gamesave files location** and **Native NMS Gamesaves**. Check that JSON and native input buttons/format choices open the corresponding folders, including the viewer destination selector and Gamesave Tools. With **Remember browsed locations** enabled, browse to a different folder of each format and verify that only its preference changes; disable it, repeat, and verify both presets remain unchanged. Send a gamesave base to replication: confirm the complete current path is visible, choose the same save, then repeat with a different format or save and with Cancel. With a disposable native pair, verify replication creates new output only, archive/shelve changes produce readable JSON only, the compatible Aligner receives a base snapshot, and changed source/mapping or missing metadata prevents unsafe hand-offs. See `NATIVE-GAMESAVE.md` for the additional native acceptance gates.

## 5. Viewer navigation and preference acceptance test (v1.6.1 and later)

Build with ` .\build-windows.ps1 -Version v1.6.1`. In Points and Shapes (both renderer backends), pan away from the center, then scroll in and out with the pointer over an off-center part. Its projected location should stay beneath the pointer. Verify orbit, pan, fit and zoom limits.

With Remember unchecked, choose Shapes and open another base; it should start in Points. Check Remember in Shapes, switch to a base without matching models (temporary Points), then open a modeled base again (Shapes). Close and restart the app to check that Shapes and Remember persist. Change to Points while checked and verify persistence; uncheck Remember while viewing Shapes and verify the current display remains Shapes, but subsequent bases and restarts begin in Points. Check both the explorer and independent single-base viewers.

## 6. Base Ownership Report acceptance test (v1.6.2 and later)

Build with `.\build-windows.ps1 -Version v1.6.2`. In a disposable source folder, place an export and a nested copy with the same filename, plus an invalid `.nmsbase` export. Select **Base Ownership Report Generator**, choose the folder, and confirm the new scope screen appears with **Include sub-folders** unchecked. Cancel without creating a report, then generate one report for the top-level folder and another with sub-folders included. Confirm progress is displayed, the CSVs are written only in the selected root without replacing any existing reports, and the completion counts match the selected scope. Check the new saved part count, absolute Windows source folder, local file modification timestamp, owner column order, and final Parsing status column. Verify that the invalid export still has its source metadata and diagnostics, and that source files are unchanged. Check both Open CSV and Open destination folder. If an inaccessible test sub-folder is available, confirm the report continues for accessible exports and lists the skipped path in the completion screen.
