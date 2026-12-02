<#
.SYNOPSIS
  Tests whether `settings put system screen_brightness` actually moves the Fresco's
  backlight. Sets manual mode + 80, pauses, sets 255, pauses, then ALWAYS restores
  the original mode and value. Watch the TV while it runs.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\Test-FrescoBrightness.ps1 -TvIp 192.168.0.133
#>
param(
    [Parameter(Mandatory)][string]$TvIp,
    [int]$Port = 5555,
    [int]$LowValue = 80,
    [int]$HighValue = 255,
    [int]$HoldSeconds = 6,
    [switch]$NoPrompt
)

. (Join-Path $PSScriptRoot 'Common.ps1')
$serial = Connect-Fresco -TvIp $TvIp -Port $Port

function Get-Setting([string]$name) { ((Invoke-FrescoShell -Serial $serial -Command "settings get system $name") -join '').Trim() }
function Set-Setting([string]$name, [string]$value) { Invoke-FrescoShell -Serial $serial -Command "settings put system $name $value" | Out-Null }

$origMode = Get-Setting 'screen_brightness_mode'
$origLevel = Get-Setting 'screen_brightness'
"Original: mode=$origMode brightness=$origLevel (will be restored)"

try {
    Set-Setting 'screen_brightness_mode' 0
    "Set manual mode. Setting brightness to $LowValue. WATCH THE PICTURE."
    Set-Setting 'screen_brightness' $LowValue
    "Read back: $(Get-Setting 'screen_brightness')"
    Start-Sleep -Seconds $HoldSeconds

    "Setting brightness to $HighValue."
    Set-Setting 'screen_brightness' $HighValue
    "Read back: $(Get-Setting 'screen_brightness')"
    Start-Sleep -Seconds $HoldSeconds

    if (-not $NoPrompt) {
        $answer = Read-Host 'Did the picture visibly dim at the low value and brighten again? (y/n)'
        if ($answer -match '^[yY]') { 'RESULT: ADB brightness WORKS on this TV.' }
        else { 'RESULT: ADB brightness does NOT visibly move the backlight. Evaluate a fallback.' }
    }
}
finally {
    if ($origLevel -match '^\d+$') { Set-Setting 'screen_brightness' $origLevel }
    if ($origMode -match '^\d+$') { Set-Setting 'screen_brightness_mode' $origMode }
    "Restored: mode=$(Get-Setting 'screen_brightness_mode') brightness=$(Get-Setting 'screen_brightness')"
}
