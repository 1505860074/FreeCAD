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
param(
    [Parameter(Mandatory = $true)][string]$LibPack,
    [switch]$Reconfigure,          # re-run cmake configure before building
    [int]$Jobs = 8,                # MSBuild parallelism (/m:N)
    [string]$CMake = '',           # optional: full path to cmake.exe
    [string]$MSBuild = ''          # optional: full path to MSBuild.exe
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
& $MSBuild (Join-Path $Build 'ALL_BUILD.vcxproj') "/m:$Jobs" /p:Configuration=Release /nologo /v:m
if ($LASTEXITCODE -ne 0) { throw "msbuild failed ($LASTEXITCODE)" }

Write-Host ">>> Done: $Build\bin\FreeCAD.exe"
