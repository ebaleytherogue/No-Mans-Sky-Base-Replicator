[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('\Av?(0|[1-9][0-9]{0,4})\.(0|[1-9][0-9]{0,4})\.(0|[1-9][0-9]{0,4})\z')]
    [string]$Version,
    [string]$Python = '.venv\Scripts\python.exe',
    [string]$Node = 'node.exe',
    [ValidatePattern('\Atest_[A-Za-z0-9_]+(?:\.py)?\z')]
    [string]$TestModule
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$OriginalPythonEncoding = $env:PYTHONIOENCODING
$OriginalOutputEncoding = [Console]::OutputEncoding
$RunStarted = Get-Date
$Writer = $null
$Report = $null
$ExitCode = 1
$Version = $Version -replace '^v', ''
foreach ($Part in $Version.Split('.')) {
    if ([int]$Part -gt [uint16]::MaxValue) { throw 'Version components must be between 0 and 65535.' }
}

function Write-Report([string]$Line) {
    Write-Host $Line
    if ($null -ne $Writer) {
        $Writer.WriteLine($Line)
        $Writer.Flush()
    }
}

function Find-Application([string]$Name) {
    if (Test-Path -LiteralPath $Name -PathType Leaf) {
        return (Resolve-Path -LiteralPath $Name).Path
    }
    $Command = Get-Command $Name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($Command) { return $Command.Source }
}

function Invoke-LoggedNative([string]$Executable, [string[]]$Arguments) {
    # Windows PowerShell 5.1 wraps native stderr in ErrorRecords.
    $ErrorActionPreference = 'Continue'
    $script:NativeLines = [System.Collections.Generic.List[string]]::new()
    & $Executable @Arguments 2>&1 | ForEach-Object {
        $Line = if ($_ -is [System.Management.Automation.ErrorRecord]) { $_.Exception.Message } else { $_.ToString() }
        $script:NativeLines.Add($Line)
        Write-Report $Line
    }
    $script:NativeExit = $LASTEXITCODE
}

Push-Location -LiteralPath $PSScriptRoot
try {
    $Folder = Join-Path $PSScriptRoot "Test_Results\v$Version"
    New-Item -ItemType Directory -Path $Folder -Force | Out-Null
    $Stamp = $RunStarted.ToString('yyyyMMdd_HHmmss_fff')
    $Report = Join-Path $Folder "Test_Results_v${Version}_$Stamp.txt"
    while (Test-Path -LiteralPath $Report) {
        $Report = Join-Path $Folder "Test_Results_v${Version}_${Stamp}_$([guid]::NewGuid().ToString('N').Substring(0,8)).txt"
    }
    $Stream = [IO.File]::Open($Report, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::Read)
    $Writer = [IO.StreamWriter]::new($Stream, [Text.UTF8Encoding]::new($false))
    $env:PYTHONIOENCODING = 'utf-8'
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
    $Pattern = if ($TestModule) { $TestModule -replace '(?<!\.py)$', '.py' } else { 'test*.py' }
    Write-Report 'No Man''s Sky Base Replicator - automated source test report'
    Write-Report "Target release version (supplied): $Version"
    Write-Report "Started: $($RunStarted.ToString('yyyy-MM-dd HH:mm:ss zzz'))"
    Write-Report "Computer: $([Environment]::MachineName)"
    Write-Report "Repository: $PSScriptRoot"
    Write-Report "PowerShell: $($PSVersionTable.PSVersion)"
    Write-Report "Python scope: $Pattern"
    Write-Report "Scope: $(if ($TestModule) { 'Targeted Python only' } else { 'Full Python and both JavaScript renderer suites' })"
    $Git = Find-Application 'git.exe'
    if ($Git) {
        Write-Report 'Git commit:'
        Invoke-LoggedNative $Git @('rev-parse','HEAD')
        Write-Report 'Git branch and working tree (only branch line means clean):'
        Invoke-LoggedNative $Git @('status','--short','--branch')
        if ($NativeExit -ne 0) { Write-Report 'Git status unavailable.' }
    } else { Write-Report 'Git metadata unavailable.' }

    $Failed = $false
    $Incomplete = $false
    $PythonExe = Find-Application $Python
    Write-Report ''
    Write-Report '=== Python unittest ==='
    if (-not $PythonExe) {
        Write-Report "ERROR: Python not found: $Python. Create .venv or pass -Python."
        $Failed = $true
    } else {
        Write-Report "Python executable: $PythonExe"
        Invoke-LoggedNative $PythonExe @('--version')
        if ($NativeExit -ne 0) { $Failed = $true }
        Invoke-LoggedNative $PythonExe @('-u','-m','unittest','discover','-s','tests','-p',$Pattern,'-v')
        $TestExit = $NativeExit
        $Output = $NativeLines -join "`n"
        $Ran = [regex]::Match($Output, '(?m)^Ran (\d+) tests? in [\d.]+s\s*$')
        $Summary = [regex]::Match($Output, '(?m)^(OK|FAILED)(?: \(([^\r\n]*)\))?\s*$')
        if ($Ran.Success -and $Summary.Success) {
            $Count = [int]$Ran.Groups[1].Value
            $Details = $Summary.Groups[2].Value
            $Skipped = [int]([regex]::Match($Details, 'skipped=(\d+)').Groups[1].Value)
            $Failures = [int]([regex]::Match($Details, '(?:^|, )failures=(\d+)').Groups[1].Value)
            $Errors = [int]([regex]::Match($Details, 'errors=(\d+)').Groups[1].Value)
            $ExpectedFailures = [int]([regex]::Match($Details, 'expected failures=(\d+)').Groups[1].Value)
            $UnexpectedSuccesses = [int]([regex]::Match($Details, 'unexpected successes=(\d+)').Groups[1].Value)
            $OptionalSkips = [regex]::Matches($Output, "(?m)skipped ['\x22]Directory symlinks unavailable['\x22]\s*$").Count
            Write-Report "Python: Total: $Count; Passed: $($Count - $Skipped - $Failures - $Errors - $ExpectedFailures - $UnexpectedSuccesses); Skipped: $Skipped; Failures: $Failures; Errors: $Errors; Expected failures: $ExpectedFailures; Unexpected successes: $UnexpectedSuccesses"
            if ($OptionalSkips) { Write-Report 'Optional directory-symlink coverage unavailable.' }
            if ($Count -eq 0 -or $Summary.Groups[1].Value -ne 'OK' -or $TestExit -ne 0) { $Failed = $true }
            elseif ($Skipped -gt $OptionalSkips -or $ExpectedFailures -gt 0 -or $Count -eq $Skipped) { $Incomplete = $true }
        } else {
            Write-Report 'ERROR: Missing Python test summary.'
            $Failed = $true
        }
    }

    if (-not $TestModule) {
        Write-Report ''
        Write-Report '=== JavaScript renderer tests ==='
        $NodeExe = Find-Application $Node
        if (-not $NodeExe) {
            Write-Report "ERROR: Node.js not found: $Node. Install Node.js or pass -Node. Both renderer suites were not run."
            $Failed = $true
        } else {
            Write-Report "Node executable: $NodeExe"
            Invoke-LoggedNative $NodeExe @('--version')
            if ($NativeExit -ne 0) { $Failed = $true }
            foreach ($Suite in @('tests/test_preview_renderer.cjs','tests/test_preview_gpu.cjs')) {
                Write-Report "--- $Suite ---"
                Invoke-LoggedNative $NodeExe @($Suite)
                if ($NativeExit -ne 0) {
                    Write-Report "FAILED: $Suite (exit $NativeExit)"
                    $Failed = $true
                } else { Write-Report "PASSED: $Suite" }
            }
        }
    } else { Write-Report 'Targeted run: JavaScript suites not run. This does not replace full validation.' }

    Write-Report ''
    Write-Report '=== Validation summary ==='
    if ($Failed) { Write-Report 'Result: FAILED (test failure, missing prerequisite, or no tests discovered).'; $ExitCode = 1 }
    elseif ($Incomplete) { Write-Report 'Result: INCOMPLETE (required coverage unavailable).'; $ExitCode = 2 }
    else { Write-Report 'Result: PASSED (review any optional skips above).'; $ExitCode = 0 }
    Write-Report 'Source tests only: packaged EXE, actual GPU rendering and in-game acceptance are separate checks.'
} catch {
    Write-Report "Result: ERROR - $($_.Exception.Message)"
    $ExitCode = 1
} finally {
    Write-Report "Finished: $((Get-Date).ToString('yyyy-MM-dd HH:mm:ss zzz'))"
    Write-Report "Total elapsed: $([math]::Round(((Get-Date) - $RunStarted).TotalSeconds,2)) seconds"
    if ($null -ne $Writer) {
        $Writer.Dispose()
        $Writer = $null
        try { Copy-Item -LiteralPath $Report -Destination (Join-Path $Folder 'Latest.txt') -Force }
        catch { Write-Warning "Could not update Latest.txt: $($_.Exception.Message)"; $ExitCode = 1 }
        Write-Host "Saved test results: $Report"
    }
    $env:PYTHONIOENCODING = $OriginalPythonEncoding
    [Console]::OutputEncoding = $OriginalOutputEncoding
    Pop-Location
}
exit $ExitCode
