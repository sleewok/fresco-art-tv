param([string]$Mac = '7c:01:3e:a8:a5:3e', [string]$Bcast = '192.168.0.255', [int]$Port = 9, [string]$Unicast = '')
$m = $Mac -split ':' | ForEach-Object { [Convert]::ToByte($_, 16) }
$pkt = [byte[]](,0xFF * 6) + [byte[]]($m * 16)
$u = New-Object System.Net.Sockets.UdpClient
$u.EnableBroadcast = $true
$target = if ($Unicast) { $Unicast } else { $Bcast }
[void]$u.Send($pkt, $pkt.Length, $target, $Port)
$u.Close()
"{0} sent magic packet ({1} bytes) to {2}:{3}" -f (Get-Date -Format 'HH:mm:ss.fff'), $pkt.Length, $target, $Port
