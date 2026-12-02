<#
.SYNOPSIS
  Read-only snapshot of the Fresco: model, Android version, brightness settings,
  foreground app, and the configured screensaver (Ambient Mode) components.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\Get-FrescoInfo.ps1 -TvIp 192.168.0.133
#>
param([Parameter(Mandatory)][string]$TvIp, [int]$Port = 5555)

. (Join-Path $PSScriptRoot 'Common.ps1')
$serial = Connect-Fresco -TvIp $TvIp -Port $Port

function Get-One([string]$cmd) { (Invoke-FrescoShell -Serial $serial -Command $cmd) -join ' ' }

$focus = Invoke-FrescoShell -Serial $serial -Command 'dumpsys window' |
    Select-String -Pattern 'mCurrentFocus|mFocusedApp' | ForEach-Object { $_.Line.Trim() }

[pscustomobject]@{
    Model                 = Get-One 'getprop ro.product.model'
    AndroidVersion        = Get-One 'getprop ro.build.version.release'
    BrightnessMode        = Get-One 'settings get system screen_brightness_mode'   # 0 manual, 1 auto
    Brightness            = Get-One 'settings get system screen_brightness'        # 0-255
    ScreensaverComponents = Get-One 'settings get secure screensaver_components'
    ScreensaverDefault    = Get-One 'settings get secure screensaver_default_component'
    ScreenOffTimeoutMs    = Get-One 'settings get system screen_off_timeout'
} | Format-List

"Foreground:"
$focus
