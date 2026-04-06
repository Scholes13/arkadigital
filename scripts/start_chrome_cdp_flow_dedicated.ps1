param(
    [int]$Port = 9444,
    [string]$StartUrl = "https://labs.google/fx/id/tools/flow"
)

$launcher = Join-Path $PSScriptRoot "start_chrome_cdp_flow_profile.ps1"
if (-not (Test-Path $launcher)) {
    throw "Expected Flow profile launcher at $launcher"
}

& $launcher -ProfileName "Browser Profile 1" -Port $Port -StartUrl $StartUrl
