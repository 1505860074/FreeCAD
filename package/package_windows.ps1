# Build and package FreeCAD on a Windows machine into a fixed output directory.
# Run from the repository root (Git for Windows / Git Bash and pixi are required):
#   .\package\package_windows.ps1
#   .\package\package_windows.ps1 -MakeInstaller
param(
    [string]$BuildTag = "",
    [string]$DistDir = "",
    [switch]$MakeInstaller,
    [switch]$UploadRelease
)

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if ([string]::IsNullOrWhiteSpace($DistDir)) {
    $DistDir = $env:FREECAD_DIST_DIR
}
if ([string]::IsNullOrWhiteSpace($DistDir)) {
    $DistDir = Join-Path $RepoRoot "dist\windows"
}
if ([string]::IsNullOrWhiteSpace($BuildTag)) {
    $BuildTag = $env:BUILD_TAG
}
if ([string]::IsNullOrWhiteSpace($BuildTag)) {
    $BuildTag = "local-" + (Get-Date -Format "yyyyMMdd-HHmmss")
}

New-Item -ItemType Directory -Force -Path $DistDir | Out-Null

if (-not (Get-Command pixi -ErrorAction SilentlyContinue)) {
    throw "pixi not found in PATH"
}
if (-not (Get-Command bash -ErrorAction SilentlyContinue)) {
    throw "bash (Git Bash) not found in PATH"
}

$env:BUILD_TAG = $BuildTag
$env:FREECAD_DIST_DIR = $DistDir
$env:OS = "Windows_NT"
if ($MakeInstaller) { $env:MAKE_INSTALLER = "true" } else { $env:MAKE_INSTALLER = "false" }
if ($UploadRelease) { $env:UPLOAD_RELEASE = "true" } else { $env:UPLOAD_RELEASE = "false" }

Write-Host "============================================================"
Write-Host "FreeCAD Windows package"
Write-Host "  BUILD_TAG: $($env:BUILD_TAG)"
Write-Host "  DIST_DIR:  $($env:FREECAD_DIST_DIR)"
Write-Host "  INSTALLER: $($env:MAKE_INSTALLER)"
Write-Host "============================================================"

Push-Location $RepoRoot
try {
    Write-Host ">>> Build and install (package/bundle/build.sh)"
    & pixi run --locked "bash package/bundle/build.sh"
    if ($LASTEXITCODE -ne 0) { throw "package/bundle/build.sh failed with exit code $LASTEXITCODE" }

    Write-Host ">>> Create Windows bundle (package/bundle/windows/create_bundle.sh)"
    Push-Location (Join-Path $RepoRoot "package\bundle")
    try {
        $env:OSFOLDER = "windows"
        & pixi run --locked bash -c "cd windows && bash create_bundle.sh"
        if ($LASTEXITCODE -ne 0) { throw "windows/create_bundle.sh failed with exit code $LASTEXITCODE" }
    }
    finally {
        Pop-Location
    }
}
finally {
    Pop-Location
}

Write-Host ">>> Done. Artifacts in $($env:FREECAD_DIST_DIR):"
Get-ChildItem -Path $env:FREECAD_DIST_DIR | Format-Table Name, Length, LastWriteTime
