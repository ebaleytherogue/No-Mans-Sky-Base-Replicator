[CmdletBinding()]
param(
    [string]$Python,
    [Parameter(Mandatory = $true)]
    [ValidatePattern('\Av?(0|[1-9][0-9]{0,4})\.(0|[1-9][0-9]{0,4})\.(0|[1-9][0-9]{0,4})\z')]
    [string]$Version
)
$ErrorActionPreference = "Stop"

$releaseVersion = $Version -replace '^v', ''
$versionParts = $releaseVersion.Split('.')
foreach ($part in $versionParts) {
    if ([int]$part -gt [uint16]::MaxValue) {
        throw "Each version component must be between 0 and 65535."
    }
}
$windowsVersion = ($versionParts -join ', ') + ', 0'

Push-Location -LiteralPath $PSScriptRoot
try {
    if (-not $PSBoundParameters.ContainsKey("Python")) {
        $Python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
        if (!(Test-Path -LiteralPath $Python -PathType Leaf)) {
            throw "Repository Python was not found at '$Python'. From '$PSScriptRoot', run 'py -3.14 -m venv .venv', then install requirements-windows.txt, or pass a Windows x64 interpreter with -Python."
        }
    }
    if (!(Get-Command -Name $Python -CommandType Application -ErrorAction SilentlyContinue)) {
        throw "Python executable '$Python' could not be found. Pass a valid Windows x64 interpreter with -Python."
    }

    $pythonPlatform = & $Python -I -c "import sysconfig; print(sysconfig.get_platform())"
    if ($LASTEXITCODE -ne 0) {
        throw "Could not check the target platform of '$Python' (exit code $LASTEXITCODE)."
    }
    if ([string]$pythonPlatform -ne "win-amd64") {
        throw "The Windows x64 portable build requires x64 Python. '$Python' reports '$pythonPlatform'. Pass a Windows x64 interpreter with -Python."
    }

    & $Python -I -c "import PyInstaller; import tkinter; from PySide6.QtWebEngineWidgets import QWebEngineView"
    if ($LASTEXITCODE -ne 0) {
        $requirements = Join-Path $PSScriptRoot "requirements-windows.txt"
        throw "Build dependencies are missing or could not be imported by '$Python' (exit code $LASTEXITCODE). In PowerShell, run: & '$Python' -m pip install -r '$requirements'"
    }

    $name = "NMS Base Replicator"
    New-Item -ItemType Directory -Path build -Force | Out-Null
    $versionFile = Join-Path $PSScriptRoot "build/$name-version.txt"
    @"
VSVersionInfo(
    ffi=FixedFileInfo(
        filevers=($windowsVersion),
        prodvers=($windowsVersion),
        mask=0x3F, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)
    ),
    kids=[
        StringFileInfo([
            StringTable('040904B0', [
                StringStruct('FileDescription', 'NMS Base Replicator'),
                StringStruct('FileVersion', '$releaseVersion'),
                StringStruct('ProductName', 'NMS Base Replicator'),
                StringStruct('ProductVersion', '$releaseVersion')
            ])
        ]),
        VarFileInfo([VarStruct('Translation', [1033, 1200])])
    ]
)
"@ | Set-Content -LiteralPath $versionFile -Encoding ASCII

    # PyInstaller resolves relative data paths against the generated spec directory.
    $viewerGpu = Join-Path $PSScriptRoot 'preview_gpu.js'
    if (!(Test-Path -LiteralPath $viewerGpu -PathType Leaf)) {
        throw "Viewer GPU renderer was not found at '$viewerGpu'."
    }
    $viewerHtml = Join-Path $PSScriptRoot 'base_preview.html'
    if (!(Test-Path -LiteralPath $viewerHtml -PathType Leaf)) {
        throw "Viewer HTML template was not found at '$viewerHtml'."
    }
    & $Python -m PyInstaller --noconfirm --onedir --windowed --name $name --specpath build --add-data "$viewerHtml;." --add-data "$viewerGpu;." --version-file $versionFile wizard.py
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller failed with exit code $LASTEXITCODE."
    }
    $bundle = "dist/$name"
    foreach ($required in @("$name.exe", "_internal/_tkinter.pyd", "_internal/_tcl_data/init.tcl", "_internal/_tk_data/tk.tcl", "_internal/base_preview.html", "_internal/preview_gpu.js", "_internal/PySide6/QtWebEngineProcess.exe")) {
        if (!(Test-Path -LiteralPath "$bundle/$required" -PathType Leaf)) {
            throw "Bundle is missing $required."
        }
    }
    $handoffMarker = Join-Path $bundle 'nms-base-handoff-v1.txt'
    Set-Content -LiteralPath $handoffMarker -Encoding ASCII -Value 'NMS_BASE_HANDOFF_V1:replicator'
    if ((Get-Content -LiteralPath $handoffMarker -Raw).Trim() -cne 'NMS_BASE_HANDOFF_V1:replicator') {
        throw "Bundle hand-off protocol marker is invalid."
    }
    $exeVersion = (Get-Item -LiteralPath "$bundle/$name.exe").VersionInfo
    if ($exeVersion.FileVersion -ne $releaseVersion -or $exeVersion.ProductVersion -ne $releaseVersion) {
        throw "The built EXE does not report the expected version '$releaseVersion'."
    }
    $guideFiles = @("Base_Replicator_Base_Templates.zip", "No-Mans-Sky-Base-Replicator_About_Mac_and_Linux.md", "VIEWER-LICENSING.md", "NATIVE-GAMESAVE.md")
    Copy-Item -LiteralPath (@("LICENSE") + $guideFiles) -Destination $bundle
    # Include the notices actually shipped by the installed Qt binding packages.
    # Public redistribution requires checking all applicable Qt/Chromium terms.
    & $Python -c "import importlib.metadata as m, pathlib, shutil, sys; root=pathlib.Path(sys.argv[1]); names=('PySide6','PySide6-Essentials','PySide6-Addons','shiboken6'); [(shutil.copy2(d.locate_file(f), (root / n / f.name)) if (root / n).mkdir(parents=True, exist_ok=True) is None else None) for n in names for d in [m.distribution(n)] for f in (d.files or []) if 'licenses' in f.parts and d.locate_file(f).is_file()]" "$bundle/ThirdPartyLicenses"
    if ($LASTEXITCODE -ne 0) {
        throw "Could not collect installed Qt binding notices."
    }
    Copy-Item -LiteralPath README.md -Destination "$bundle/Windows-Quick-Start.md"
    Copy-Item -LiteralPath "Python Examples" -Destination $bundle -Recurse
    Copy-Item -LiteralPath (@("main.py", "replicator.py", "native_gamesave.py", "native_gamesave_ui.py", "native_base_edit.py", "gamesave_input.py", "archive.py", "archive_ui.py", "bulk_export.py", "duplicate_base_repair.py", "duplicate_base_ui.py", "wizard.py", "base_preview.py", "base_preview.html", "preview_gpu.js", "preview_models.py", "preview_session.py", "preview_window.py", "companion_handoff.py", "base_file_ui.py", "base_files.py", "preferences.py", "gamesave_base_report.py", "ownership_report.py", "galaxy_names.py", "requirements-windows.txt") + $guideFiles) -Destination "$bundle/Python Examples"
    Copy-Item -LiteralPath README.md -Destination "$bundle/Python Examples/README.md"
    Expand-Archive -LiteralPath Base_Replicator_Base_Templates.zip -DestinationPath "$bundle/Placeholder_Bases"
    & $Python -c "import sys; from pathlib import Path; from archive import discover_templates; discover_templates(Path(sys.argv[1]))" "$bundle/Placeholder_Bases"
    if ($LASTEXITCODE -ne 0) {
        throw "The bundled placeholder bases failed validation."
    }

    # Developer-only files must not enter the portable application or its ZIP.
    $developmentFiles = Get-ChildItem -LiteralPath $bundle -Recurse -Force | Where-Object {
        $_.Name -in @('Release_Notes', 'Test_Results', 'test-windows.ps1', 'TESTING.md') -or
        $_.Name -like '*_Release_Notes.md' -or $_.Name -like 'Test_Results_*.txt'
    }
    if ($developmentFiles) {
        throw "Portable bundle contains development-only files: $($developmentFiles.FullName -join ', ')"
    }

    $zip = "dist/NMS-Base-Replicator-Windows-x64-Portable_v$releaseVersion.zip"
    Compress-Archive -LiteralPath $bundle -DestinationPath $zip -CompressionLevel Optimal -Force
    Write-Output (Get-Item -LiteralPath $zip).FullName
} finally {
    Pop-Location
}
