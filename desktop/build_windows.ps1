param(
    [string]$Python = "python",
    [string]$PyInstallerHome = ""
)

$ErrorActionPreference = "Stop"
$here = $PSScriptRoot
$skill = Split-Path $here -Parent
$repoParent = Split-Path $skill -Parent

if ($PyInstallerHome) {
    $env:PYTHONPATH = $PyInstallerHome + $(if ($env:PYTHONPATH) { ";" + $env:PYTHONPATH } else { "" })
}

$runtimeCandidates = @(
    (Join-Path $skill ".skill-runtimes\pdf-to-epub\pylibs"),
    (Join-Path $repoParent ".skill-runtimes\pdf-to-epub\pylibs")
)
$runtime = $runtimeCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $runtime) {
    Write-Host "Runtime not found. Installing via scripts\install_runtime.py ..."
    & $Python (Join-Path $skill "scripts\install_runtime.py")
    if ($LASTEXITCODE -ne 0) { throw "Runtime installation failed." }
}

& $Python -c "import PyInstaller" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "PyInstaller is missing. Install it with:"
    Write-Host "  $Python -m pip install pyinstaller"
    exit 2
}

$work = Join-Path $here "build"
$dist = Join-Path $here "dist"
New-Item -ItemType Directory -Force -Path $work, $dist | Out-Null

& $Python -m PyInstaller --noconfirm --clean --distpath $dist --workpath $work (Join-Path $here "pdf_to_epub.spec")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed." }

$outDir = Join-Path $dist "PDF-to-EPUB"
Copy-Item (Join-Path $here "README-Windows.txt") (Join-Path $outDir "README-Windows.txt") -Force
$outDir | Write-Host "Built:"

$zip = Join-Path $dist "pdf-to-epub-windows-x64.zip"
if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -LiteralPath $outDir -DestinationPath $zip -CompressionLevel Optimal
Write-Host "Release zip: $zip"
