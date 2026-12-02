<#
.SYNOPSIS
  Read-only discovery of the onn Gallery Mode package/activity. Lists packages
  matching gallery|art|onn|ambient|dream|screensaver, resolves each one's launcher
  activity, and writes everything to results\gallery-packages-<timestamp>.txt.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\Find-GalleryPackage.ps1 -TvIp 192.168.0.133
.NOTES
  For the best result, run once with the TV on the home screen and once while
  Gallery Mode is displayed (use Get-FrescoInfo.ps1 for the foreground app).
#>
param(
    [Parameter(Mandatory)][string]$TvIp,
    [int]$Port = 5555,
    [string]$Pattern = 'gallery|art|onn|ambient|dream|screensaver'
)

. (Join-Path $PSScriptRoot 'Common.ps1')
$serial = Connect-Fresco -TvIp $TvIp -Port $Port
$outFile = Join-Path (Get-ResultsDir) ("gallery-packages-{0:yyyyMMdd-HHmmss}.txt" -f (Get-Date))

$report = New-Object System.Collections.Generic.List[string]
function Add-Line([string]$s) { $report.Add($s); $s }

Add-Line "Pattern: $Pattern"
Add-Line ""
Add-Line "== Screensaver settings =="
Add-Line ("screensaver_components      : " + ((Invoke-FrescoShell -Serial $serial -Command 'settings get secure screensaver_components') -join ' '))
Add-Line ("screensaver_default_component: " + ((Invoke-FrescoShell -Serial $serial -Command 'settings get secure screensaver_default_component') -join ' '))
Add-Line ""

$pkgs = Invoke-FrescoShell -Serial $serial -Command 'pm list packages' |
    ForEach-Object { $_ -replace '^package:', '' } |
    Where-Object { $_ -match $Pattern } | Sort-Object -Unique

Add-Line "== Matching packages ($($pkgs.Count)) =="
foreach ($p in $pkgs) {
    Add-Line $p
    $act = Invoke-FrescoShell -Serial $serial -Command "cmd package resolve-activity --brief -c android.intent.category.LAUNCHER $p"
    $component = $act | Where-Object { $_ -match '/' } | Select-Object -Last 1
    if ($component) { Add-Line "    launcher activity: $component    ->  am start -n $component" }
}

$report | Set-Content -LiteralPath $outFile -Encoding utf8
""
"Saved to $outFile"
