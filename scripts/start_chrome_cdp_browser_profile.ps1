param(
    [Parameter(Mandatory = $false)]
    [string]$ProfileName = "Browser Profile 1",

    [Parameter(Mandatory = $false)]
    [int]$Port = 9444,

    [Parameter(Mandatory = $false)]
    [string]$StartUrl = "https://labs.google/fx/id/tools/flow",

    [Parameter(Mandatory = $false)]
    [string]$UserDataDir = "",

    [Parameter(Mandatory = $false)]
    [string]$RemoteDebuggingAddress = "127.0.0.1",

    [Parameter(Mandatory = $false)]
    [switch]$SkipDockerExpose,

    [Parameter(Mandatory = $false)]
    [string]$DockerExposeTargetAddress = "::1"
)

function Get-ProfileSlug {
    param([string]$Name)

    $rawName = if ($null -eq $Name) { "" } else { $Name }
    $trimmed = $rawName.Trim().ToLowerInvariant()
    if ([string]::IsNullOrWhiteSpace($trimmed)) {
        return "main"
    }

    $slug = [System.Text.RegularExpressions.Regex]::Replace($trimmed, "[^a-z0-9]+", "-")
    $slug = [System.Text.RegularExpressions.Regex]::Replace($slug, "-{2,}", "-").Trim("-")
    if ([string]::IsNullOrWhiteSpace($slug)) {
        return "main"
    }
    return $slug
}

function Ensure-PortProxy {
    param(
        [int]$ListenPort,
        [string]$ConnectAddress,
        [int]$ConnectPort
    )

    & netsh interface portproxy delete v4tov4 listenaddress=0.0.0.0 listenport=$ListenPort | Out-Null
    & netsh interface portproxy delete v4tov6 listenaddress=0.0.0.0 listenport=$ListenPort | Out-Null
    & netsh interface portproxy add v4tov6 listenaddress=0.0.0.0 listenport=$ListenPort connectaddress=$ConnectAddress connectport=$ConnectPort | Out-Null
}

function Ensure-FirewallRule {
    param(
        [int]$Port
    )

    $ruleName = "Arka Browser CDP $Port"
    $existing = Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue
    if (-not $existing) {
        & netsh advfirewall firewall add rule name="$ruleName" dir=in action=allow protocol=TCP localport=$Port | Out-Null
    }
}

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

if ([string]::IsNullOrWhiteSpace($Env:LOCALAPPDATA)) {
    throw "LOCALAPPDATA is not set, cannot build an isolated browser profile."
}

$profileSlug = Get-ProfileSlug -Name $ProfileName
$resolvedProfileName = if ([string]::IsNullOrWhiteSpace($ProfileName)) { "Browser Profile" } else { $ProfileName.Trim() }
$profileRoot = Join-Path $Env:LOCALAPPDATA "arka"
$userDataDir = if ([string]::IsNullOrWhiteSpace($UserDataDir)) {
    Join-Path $profileRoot "browser-cdp-$profileSlug"
} else {
    $UserDataDir.Trim()
}
$cdpUrl = "http://127.0.0.1:$Port"

New-Item -ItemType Directory -Force -Path $userDataDir | Out-Null

$arguments = @(
    "--remote-debugging-address=$RemoteDebuggingAddress",
    "--remote-debugging-port=$Port",
    "--user-data-dir=$userDataDir",
    "--no-first-run",
    "--no-default-browser-check",
    "--new-window",
    $StartUrl
)

Start-Process -FilePath $browserPath -ArgumentList $arguments | Out-Null

if (-not $SkipDockerExpose) {
    Ensure-PortProxy -ListenPort $Port -ConnectAddress $DockerExposeTargetAddress -ConnectPort $Port
    Ensure-FirewallRule -Port $Port
}

$credentialsJson = @{
    cdp_url = $cdpUrl
    profile_name = $resolvedProfileName
    profile_slug = $profileSlug
    browser_port = $Port
    user_data_dir = $userDataDir
} | ConvertTo-Json -Compress

Write-Host "Started browser CDP endpoint on port $Port"
Write-Host "Profile name : $resolvedProfileName"
Write-Host "Profile slug : $profileSlug"
Write-Host "User data dir: $userDataDir"
Write-Host "CDP endpoint : $cdpUrl/json/version"
$dockerExposeMessage = if ($SkipDockerExpose) { "skipped" } else { "0.0.0.0:${Port} -> ${DockerExposeTargetAddress}:${Port}" }
Write-Host "Docker expose: $dockerExposeMessage"
Write-Host "Account creds : $credentialsJson"
