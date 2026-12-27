param(
    [switch]$Clean
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$VenvPy = Join-Path $Root '.venv\Scripts\python.exe'
$Spec = Join-Path $PSScriptRoot 'youtube_downloader.spec'

if (-not (Test-Path $VenvPy)) {
    throw "Virtual environment Python not found at $VenvPy. Create .venv and install dependencies first."
}

if ($Clean) {
    Remove-Item -Recurse -Force (Join-Path $Root 'build'), (Join-Path $Root 'dist') -ErrorAction SilentlyContinue
}

Write-Host "Building standalone Windows executable..."
& $VenvPy -m PyInstaller --noconfirm --workpath (Join-Path $Root 'build') --distpath (Join-Path $Root 'dist') $Spec
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed with exit code $LASTEXITCODE"
}

$ExePath = Join-Path $Root 'dist\YouTubeDownloader.exe'
if (Test-Path $ExePath) {
    $SizeMB = [Math]::Round((Get-Item $ExePath).Length / 1MB, 1)
    Write-Host "Build succeeded: $ExePath ($SizeMB MB)"
} else {
    throw "Expected output executable not found at $ExePath"
}
