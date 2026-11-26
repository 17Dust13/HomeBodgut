$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    throw "Missing .venv\Scripts\python.exe. Create the virtual environment and install dependencies."
}

$innoCompiler = (Get-Command "ISCC.exe" -ErrorAction SilentlyContinue).Source
if (-not $innoCompiler) {
    $innoLocations = @(
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 7\ISCC.exe"),
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
        (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 7\ISCC.exe"),
        (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
        (Join-Path $env:ProgramFiles "Inno Setup 7\ISCC.exe"),
        (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe")
    )
    $innoCompiler = $innoLocations | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $innoCompiler) {
    throw "Inno Setup 6/7 not found. Install it from https://jrsoftware.org/isinfo.php and retry."
}

Set-Location $projectRoot
& $python -m pip install -r requirements.txt -r installer\requirements-build.txt
if ($LASTEXITCODE -ne 0) {
    throw "Failed to install build dependencies."
}

$appVersion = (& $python -c "from budget import __version__; print(__version__)").Trim()
if ($LASTEXITCODE -ne 0 -or $appVersion -notmatch '^\d+\.\d+\.\d+$') {
    throw "Could not read a valid application version from budget.__version__."
}

& $python -m PyInstaller installer\HomeBudget.spec --noconfirm --clean `
    --distpath dist --workpath build\pyinstaller
if ($LASTEXITCODE -ne 0) {
    throw "Failed to package the application."
}

$outputDirectory = Join-Path $projectRoot "dist\installer"
New-Item -ItemType Directory -Force -Path $outputDirectory | Out-Null
& $innoCompiler "/DAppVersion=$appVersion" installer\HomeBudget.iss
if ($LASTEXITCODE -ne 0) {
    throw "Failed to compile the Inno Setup installer."
}

Write-Host ("Installer ready: {0}" -f (Join-Path $outputDirectory "HomeBudget-Setup.exe"))
