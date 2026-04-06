param(
    [Parameter(Mandatory = $false)]
    [string]$ProfileName = "Browser Profile 1",

    [Parameter(Mandatory = $false)]
    [int]$Port = 9444,

    [Parameter(Mandatory = $false)]
    [string]$StartUrl = "https://labs.google/fx/id/tools/flow"
)

$launcher = Join-Path $PSScriptRoot "start_chrome_cdp_browser_profile.ps1"
if (-not (Test-Path $launcher)) {
    throw "Generic browser profile launcher not found: $launcher"
}

& $launcher -ProfileName $ProfileName -Port $Port -StartUrl $StartUrl
