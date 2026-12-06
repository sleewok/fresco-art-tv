# Sends one Wake-on-LAN magic packet. -Mac is the TV's MAC. Give -Bcast (your subnet's broadcast address) or -Unicast (the TV's IP). Nothing is assumed.
param([Parameter(Mandatory)][string]$Mac, [string]$Bcast = '', [int]$Port = 9, [string]$Unicast = '')
if (-not $Bcast -and -not $Unicast) { throw 'Give -Bcast or -Unicast.' }
$m = $Mac -split ':' | ForEach-Object { [Convert]::ToByte($_, 16) }
$pkt = [byte[]](,0xFF * 6) + [byte[]]($m * 16)
$u = New-Object System.Net.Sockets.UdpClient
$u.EnableBroadcast = $true
$target = if ($Unicast) { $Unicast } else { $Bcast }
[void]$u.Send($pkt, $pkt.Length, $target, $Port)
$u.Close()
"{0} sent magic packet ({1} bytes) to {2}:{3}" -f (Get-Date -Format 'HH:mm:ss.fff'), $pkt.Length, $target, $Port
