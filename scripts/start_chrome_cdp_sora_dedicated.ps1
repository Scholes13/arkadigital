param(
    [int]$Port = 9222,
    [string]$StartUrl = "https://sora.chatgpt.com/library"
)

$chromeCandidates = @(
    "$Env:ProgramFiles\Google\Chrome\Application\chrome.exe",
    "$Env:ProgramFiles(x86)\Google\Chrome\Application\chrome.exe",
    "$Env:ProgramFiles\Microsoft\Edge\Application\msedge.exe",
    "$Env:ProgramFiles(x86)\Microsoft\Edge\Application\msedge.exe"
)

$browserPath = $chromeCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $browserPath) {
    throw "Chrome or Edge not found. Install Chrome/Edge or adjust this script."
}

$profileRoot = Join-Path $Env:LOCALAPPDATA "arka"
$userDataDir = Join-Path $profileRoot "sora-cdp-profile"

New-Item -ItemType Directory -Force -Path $userDataDir | Out-Null

$arguments = @(
    "--remote-debugging-address=0.0.0.0",
    "--remote-debugging-port=$Port",
    "--user-data-dir=$userDataDir",
    "--no-first-run",
    "--no-default-browser-check",
    "--new-window",
    $StartUrl
)

Start-Process -FilePath $browserPath -ArgumentList $arguments | Out-Null

Write-Host "Started browser CDP endpoint on port $Port"
Write-Host "User data dir: $userDataDir"
Write-Host "Open this in a browser if needed: http://127.0.0.1:$Port/json/version"
