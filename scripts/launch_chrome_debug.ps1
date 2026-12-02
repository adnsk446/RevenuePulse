# Launch a dedicated Chrome instance with remote debugging enabled for RevenuePulse
param(
    [int]$Port = 9222,
    [string]$Url = "http://127.0.0.1:8501",
    [switch]$Headless
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$ProfileDir = Join-Path $RepoRoot ".chrome-debug-profile"
New-Item -ItemType Directory -Force -Path $ProfileDir | Out-Null

$ChromeExe = "C:\Program Files\Google\Chrome\Application\chrome.exe"
if (-not (Test-Path $ChromeExe)) {
    throw "Chrome executable not found at $ChromeExe"
}

$ArgsList = @(
    "--user-data-dir=$ProfileDir",
    "--remote-debugging-port=$Port",
    "--no-first-run",
    "--no-default-browser-check"
)
if ($Headless) {
    $ArgsList += "--headless=new"
}
$ArgsList += $Url

Start-Process -FilePath $ChromeExe -ArgumentList $ArgsList
Write-Host "Launched Chrome with dedicated profile at $ProfileDir on CDP port $Port -> $Url"
