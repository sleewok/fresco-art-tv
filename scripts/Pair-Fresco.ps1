<#
.SYNOPSIS
  One-time pairing for Android "Wireless debugging" (Developer options). Uses the
  PAIRING address and code shown in the "Pair device with pairing code" dialog.
  This is NOT the port you use afterwards: the main Wireless debugging screen shows
  a different IP:port for connecting; pass that port as -Port to the other scripts.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\Pair-Fresco.ps1 -PairAddress <TV_IP>:<pairing-port> -Code <6 digits>
.NOTES
  The code is single-use and expires when the dialog closes on the TV.
#>
param(
    [Parameter(Mandatory)][string]$PairAddress,
    [Parameter(Mandatory)][string]$Code
)

. (Join-Path $PSScriptRoot 'Common.ps1')
if ($PairAddress -notmatch '^\d{1,3}(\.\d{1,3}){3}:\d{2,5}$') { throw "PairAddress must look like <TV_IP>:<pairing-port> (the address in the pairing dialog)" }
if ($Code -notmatch '^\d{6}$') { throw "Code must be the 6-digit pairing code" }

$adb = Get-AdbPath
$out = & $adb pair $PairAddress $Code | Out-String
$out.Trim()
if ($out -notmatch 'Successfully paired') { throw "Pairing failed. Reopen the pairing dialog on the TV for a fresh code and port." }
"Paired. Now use the connect port from the main Wireless debugging screen with -Port."
