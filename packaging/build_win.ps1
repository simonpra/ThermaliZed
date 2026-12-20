$ErrorActionPreference = 'Stop'

# Resolve repository root (parent of packaging/)
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

# Read version from VERSION file (single source of truth)
$Version = (Get-Content -Raw 'VERSION').Trim()
$AppName = 'ThermaliZed'
$ZipName = "${AppName}_Win_x64_v${Version}.zip"
$ZipPath = Join-Path 'dist' $ZipName

# Select Python interpreter: explicit $env:PYTHON > python
$PythonBin = if ($env:PYTHON) { $env:PYTHON } else { 'python' }

Write-Host "=================================================="
Write-Host "  Building $AppName (Win x64) - version $Version"
Write-Host "  Python: $PythonBin"
Write-Host "=================================================="

Write-Host ""
Write-Host "[1/3] Cleaning previous builds..."
Remove-Item -Recurse -Force 'build' -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force 'dist' -ErrorAction SilentlyContinue

Write-Host ""
Write-Host "[2/3] Building executable bundle with PyInstaller..."
& $PythonBin -m PyInstaller ThermaliZed.spec --clean --noconfirm
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller build failed with exit code $LASTEXITCODE"
}

$ExePath = Join-Path "dist\$AppName" "$AppName.exe"
if (-not (Test-Path $ExePath)) {
    throw "Error: $ExePath not found. Build failed?"
}

Write-Host ""
Write-Host "[3/3] Creating portable ZIP archive..."
Compress-Archive -Path "dist\$AppName" -DestinationPath $ZipPath -Force

$SizeMB = [Math]::Round((Get-Item $ZipPath).Length / 1MB, 2)
Write-Host ""
Write-Host "Archive created: $ZipPath ($SizeMB MB)"
