<#
.SYNOPSIS
  Read-only check whether this TV can use the package's backlight control, which needs the
  Realtek TV service and framework library. Nothing is changed on the TV. If the result is
  NOT SUPPORTED, switch input_boolean.fresco_backlight_control_disabled ON in Home Assistant;
  everything else in the package works without it.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\Test-BacklightSupport.ps1 -TvIp <TV_IP>
#>
param([Parameter(Mandatory)][string]$TvIp, [int]$Port = 5555)

. (Join-Path $PSScriptRoot 'Common.ps1')
$serial = Connect-Fresco -TvIp $TvIp -Port $Port

function Test-Shell([string]$cmd) {
    try { return (((Invoke-FrescoShell -Serial $serial -Command $cmd) -join ' ').Trim()) } catch { return '' }
}

$lib = Test-Shell 'ls /system/framework/vendor.rtk.tv-V1-java.jar 2>/dev/null && echo FOUND'
$svc = Test-Shell 'service list 2>/dev/null | grep -c vendor.rtk.tv.IAidlRtkTvService'
$model = Test-Shell 'getprop ro.product.model'

"Model                                      : $model"
"vendor.rtk.tv-V1-java.jar present          : $(if ($lib -match 'FOUND') { 'yes' } else { 'no' })"
"vendor.rtk.tv.IAidlRtkTvService registered : $(if ($svc -match '^[1-9]') { 'yes' } else { 'no' })"
if (($lib -match 'FOUND') -and ($svc -match '^[1-9]')) {
    'RESULT: LIKELY SUPPORTED. Leave "Backlight control DISABLED" off. (This only checks the pieces exist; the package never moves the backlight unless art is in front.)'
}
else {
    'RESULT: NOT SUPPORTED. Switch "Backlight control DISABLED" (input_boolean.fresco_backlight_control_disabled) ON.'
}
