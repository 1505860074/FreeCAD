# Build FreeCAD (Lite source tree) on Windows with Visual Studio 2022 Build Tools
# (MSVC) + the official LibPack. The build directory is fixed to <repo>/build/lite
# so incremental builds are preserved between runs.
#
# NOTE (未做说明，完成后删除): Windows 侧尚未接入 tools/lite 公共体检/快照/测试工具，
# 详见 tools/lite/windows/README.md 的“未做说明”一节。
#
# Prerequisites (see README.md "Windows 手动编译（LibPack + VS 2022）"):
#   - VS 2022 Build Tools with the VCTools workload, CMake >= 3.22
#   - extracted LibPack (directory containing FREECAD_LIBPACK_VERSION)
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File tools\lite\windows\build_lite.ps1 -LibPack D:\FreeCAD\libpack
#   powershell -ExecutionPolicy Bypass -File tools\lite\windows\build_lite.ps1 -LibPack D:\FreeCAD\libpack -Reconfigure
#   powershell -ExecutionPolicy Bypass -File tools\lite\windows\build_lite.ps1 -LibPack D:\FreeCAD\libpack -ProgressInterval 5
param(
    [Parameter(Mandatory = $true)][string]$LibPack,
    [switch]$Reconfigure,          # re-run cmake configure before building
    [int]$Jobs = 8,                # MSBuild parallelism (/m:N)
    [string]$CMake = '',           # optional: full path to cmake.exe
    [string]$MSBuild = '',         # optional: full path to MSBuild.exe
    [int]$ProgressInterval = 10    # seconds between MSBuild progress reports (0 disables)
)
$ErrorActionPreference = 'Stop'

$Source = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
$Build  = Join-Path $Source 'build\lite'

if (-not (Test-Path (Join-Path $LibPack 'FREECAD_LIBPACK_VERSION'))) {
    throw "LibPack not found: $LibPack (expecting FREECAD_LIBPACK_VERSION inside; see README)"
}

if (-not $CMake) {
    $cmd = Get-Command cmake -ErrorAction SilentlyContinue
    if ($cmd) { $CMake = $cmd.Source }
    else {
        $cand = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages" -Recurse -Filter cmake.exe -ErrorAction SilentlyContinue |
            Where-Object { $_.FullName -match '\\bin\\cmake\.exe$' } | Select-Object -First 1
        if ($cand) { $CMake = $cand.FullName }
    }
}
if (-not $CMake) { throw 'cmake not found; pass -CMake <path to cmake.exe>' }

if (-not $MSBuild) {
    $vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
    if (Test-Path $vswhere) {
        $vsPath = & $vswhere -latest -products * -property installationPath 2>$null | Select-Object -First 1
        if ($vsPath) {
            $cand = Join-Path $vsPath 'MSBuild\Current\Bin\amd64\MSBuild.exe'
            if (Test-Path $cand) { $MSBuild = $cand }
        }
    }
    if (-not $MSBuild) {
        $MSBuild = 'C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\MSBuild\Current\Bin\amd64\MSBuild.exe'
    }
}
if (-not (Test-Path $MSBuild)) { throw "MSBuild not found; pass -MSBuild <path to MSBuild.exe>" }

function Get-ProjectReferences([string]$ProjectFile)
{
    $references = New-Object System.Collections.Generic.List[string]
    try {
        $text = [System.IO.File]::ReadAllText($ProjectFile)
    }
    catch {
        return $references.ToArray()
    }
    foreach ($match in [regex]::Matches($text, '<ProjectReference\s+Include="([^"]+)"')) {
        $ref = $match.Groups[1].Value
        if (-not [System.IO.Path]::IsPathRooted($ref)) {
            $ref = Join-Path (Split-Path -Parent $ProjectFile) $ref
        }
        $references.Add([System.IO.Path]::GetFullPath($ref))
    }
    return $references.ToArray()
}

function Get-BuildCompileTargets([string]$AllBuildProject)
{
    $seen = New-Object 'System.Collections.Generic.HashSet[string]' ([System.StringComparer]::OrdinalIgnoreCase)
    $targets = New-Object System.Collections.Generic.List[string]
    $pending = New-Object System.Collections.Generic.Stack[string]
    foreach ($ref in Get-ProjectReferences $AllBuildProject) {
        if ($seen.Add($ref)) {
            $pending.Push($ref)
        }
    }
    while ($pending.Count -gt 0) {
        $project = $pending.Pop()
        if (-not (Test-Path -LiteralPath $project)) {
            continue
        }
        $text = ''
        try {
            $text = [System.IO.File]::ReadAllText($project)
        }
        catch {
            continue
        }
        if ($text -match '<ClCompile\s+Include=') {
            $targets.Add([System.IO.Path]::GetFileNameWithoutExtension($project))
        }
        foreach ($ref in Get-ProjectReferences $project) {
            if ($seen.Add($ref)) {
                $pending.Push($ref)
            }
        }
    }
    return $targets.ToArray()
}

function Get-BuildProgress([string]$LogFile, [string[]]$Targets)
{
    $targetSet = New-Object 'System.Collections.Generic.HashSet[string]' ([System.StringComparer]::OrdinalIgnoreCase)
    foreach ($target in $Targets) {
        [void]$targetSet.Add($target)
    }
    $completed = New-Object 'System.Collections.Generic.HashSet[string]' ([System.StringComparer]::OrdinalIgnoreCase)
    $lastCompleted = ''
    if (Test-Path -LiteralPath $LogFile) {
        try {
            $stream = [System.IO.File]::Open(
                $LogFile,
                [System.IO.FileMode]::Open,
                [System.IO.FileAccess]::Read,
                [System.IO.FileShare]::ReadWrite
            )
            try {
                $reader = New-Object System.IO.StreamReader($stream, [System.Text.Encoding]::UTF8)
                $text = $reader.ReadToEnd()
                $reader.Dispose()
            }
            finally {
                $stream.Dispose()
            }
            foreach ($match in [regex]::Matches($text, '([A-Za-z0-9_.\-]+)\.vcxproj -> ')) {
                $name = $match.Groups[1].Value
                if ($targetSet.Contains($name) -and $completed.Add($name)) {
                    $lastCompleted = $name
                }
            }
        }
        catch {
            # The log may be mid-write; retry on the next report.
        }
    }
    return [pscustomobject]@{ Completed = $completed.Count; Last = $lastCompleted }
}

if ($Reconfigure -or -not (Test-Path (Join-Path $Build 'ALL_BUILD.vcxproj'))) {
    Write-Host '>>> CMake configure'
    Push-Location $Source
    try {
        & $CMake -B $Build --preset release `
            -DCMAKE_VS_NO_COMPILE_BATCHING=ON `
            -DCMAKE_BUILD_TYPE=Release `
            -DFREECAD_USE_PCH=OFF `
            -DFREECAD_RELEASE_PDB=OFF `
            -DBUILD_TUX=ON `
            -DFREECAD_LIBPACK_DIR="$LibPack" `
            -DFREECAD_COPY_DEPEND_DIRS_TO_BUILD=ON `
            -DFREECAD_COPY_LIBPACK_BIN_TO_BUILD=ON `
            -DFREECAD_COPY_PLUGINS_BIN_TO_BUILD=ON `
            -DCMAKE_CXX_FLAGS="/DWIN32 /D_WINDOWS /GR /EHsc /utf-8" `
            -DCMAKE_C_FLAGS="/DWIN32 /D_WINDOWS /utf-8"
        if ($LASTEXITCODE -ne 0) { throw "cmake configure failed ($LASTEXITCODE)" }
    }
    finally { Pop-Location }
}

Write-Host ">>> MSBuild ($Jobs parallel)"
# Do not pass /p:TrackFileAccess=false here: it disables the MSBuild .tlog
# tracking used for incremental builds (the upstream CI only uses it together
# with ccache) and forces a full rebuild on every invocation.
$allBuild = Join-Path $Build 'ALL_BUILD.vcxproj'
$compileTargets = @(Get-BuildCompileTargets $allBuild)
$totalTargets = $compileTargets.Count
$progressLog = Join-Path ([System.IO.Path]::GetTempPath()) ("freecad-lite-msbuild-{0}.log" -f $PID)
Remove-Item -LiteralPath $progressLog -Force -ErrorAction SilentlyContinue

# Keep the normal console output live via the console logger and add a file
# logger only for counting finished compile targets in the progress reports.
$msbuildArgs = "`"$allBuild`" /m:$Jobs /p:Configuration=Release /nologo /v:m `"/flp:LogFile=$progressLog;Verbosity=minimal;Encoding=UTF-8`""
$startInfo = New-Object System.Diagnostics.ProcessStartInfo
$startInfo.FileName = $MSBuild
$startInfo.Arguments = $msbuildArgs
$startInfo.UseShellExecute = $false
$buildStart = Get-Date
$lastReport = $buildStart
$process = [System.Diagnostics.Process]::Start($startInfo)
$exitCode = -1
try {
    while (-not $process.HasExited) {
        Start-Sleep -Milliseconds 500
        if ($ProgressInterval -le 0) {
            continue
        }
        $now = Get-Date
        if (($now - $lastReport).TotalSeconds -lt $ProgressInterval) {
            continue
        }
        $lastReport = $now
        $progress = Get-BuildProgress $progressLog $compileTargets
        $elapsed = $now - $buildStart
        $elapsedText = '{0:00}:{1:00}:{2:00}' -f [int]$elapsed.TotalHours, $elapsed.Minutes, $elapsed.Seconds
        $line = ">>> Progress: $($progress.Completed)/$totalTargets compile targets, elapsed $elapsedText"
        if ($progress.Last) {
            $line += ", last: $($progress.Last)"
        }
        Write-Host $line
    }
    $process.WaitForExit()
    $exitCode = $process.ExitCode
    $elapsed = (Get-Date) - $buildStart
    $elapsedText = '{0:00}:{1:00}:{2:00}' -f [int]$elapsed.TotalHours, $elapsed.Minutes, $elapsed.Seconds
    $final = Get-BuildProgress $progressLog $compileTargets
    Write-Host ">>> MSBuild finished: $($final.Completed)/$totalTargets compile targets, elapsed $elapsedText"
}
finally {
    Remove-Item -LiteralPath $progressLog -Force -ErrorAction SilentlyContinue
}
if ($exitCode -ne 0) { throw "msbuild failed ($exitCode)" }

Write-Host ">>> Done: $Build\bin\FreeCAD.exe"
