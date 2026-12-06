# Sends a wake packet at a chosen time and logs, at ~250 ms resolution, when the TV answers ping and each port.
# -Method wol (UDP magic packet, broadcast then unicast) or tcp (connect to 8008, 8010 and 6465).
# -Ip is the TV's address. For -Method wol also give -Mac (the TV's Wi-Fi or Ethernet MAC) and -Bcast (your subnet's broadcast address). Nothing is assumed.
param([Parameter(Mandatory)][string]$Ip, [string]$StartAt = '', [ValidateSet('wol', 'tcp')][string]$Method = 'wol', [int]$Watch = 90,
      [string]$Mac = '', [string]$Bcast = '', [int]$AfterLossSec = 0)
if ($Method -eq 'wol' -and (-not $Mac -or -not $Bcast)) { throw 'Method wol needs -Mac and -Bcast (no defaults are built in).' }
if ($AfterLossSec -gt 0) {
    $ping0 = New-Object System.Net.NetworkInformation.Ping; $lossSince = $null
    while ($true) {
        $ok = $false; try { $ok = ($ping0.Send($Ip, 300).Status -eq 'Success') } catch {}
        if ($ok) { $lossSince = $null } elseif (-not $lossSince) { $lossSince = Get-Date; ('{0} ping lost' -f $lossSince.ToString('HH:mm:ss.fff')) }
        if ($lossSince -and ((Get-Date) - $lossSince).TotalSeconds -ge $AfterLossSec) { break }
        Start-Sleep -Milliseconds 200
    }
}
if ($StartAt) { while ((Get-Date) -lt [datetime]::Parse($StartAt)) { Start-Sleep -Milliseconds 200 } }
$ping = New-Object System.Net.NetworkInformation.Ping
$t0 = Get-Date
function Send-Wake {
    if ($Method -eq 'wol') {
        $m = $Mac -split ':' | ForEach-Object { [Convert]::ToByte($_, 16) }
        $pkt = [byte[]](,0xFF * 6) + [byte[]]($m * 16)
        $u = New-Object System.Net.Sockets.UdpClient; $u.EnableBroadcast = $true
        [void]$u.Send($pkt, $pkt.Length, $Bcast, 9); [void]$u.Send($pkt, $pkt.Length, $Ip, 9); $u.Close()
    } else {
        foreach ($p in 8008, 8010, 6465) { $c = New-Object System.Net.Sockets.TcpClient; [void]$c.ConnectAsync($Ip, $p); Start-Sleep -Milliseconds 300; $c.Close() }
    }
}
Send-Wake
"{0} wake ({1}) sent" -f $t0.ToString('HH:mm:ss.fff'), $Method
$seen = @{}
while (((Get-Date) - $t0).TotalSeconds -lt $Watch) {
    $el = [math]::Round(((Get-Date) - $t0).TotalSeconds, 1)
    if (-not $seen.ContainsKey('ping')) { try { if ($ping.Send($Ip, 200).Status -eq 'Success') { $seen['ping'] = $el; "ping at +$el s" } } catch {} }
    foreach ($p in 5555, 6466, 8008, 8009) {
        if (-not $seen.ContainsKey("p$p")) {
            $c = New-Object System.Net.Sockets.TcpClient
            $t = $c.ConnectAsync($Ip, $p)
            if ($t.Wait(150) -and $c.Connected) { $seen["p$p"] = $el; "port $p at +$el s" }
            $c.Close()
        }
    }
    if ($seen.ContainsKey('p5555') -and $seen.ContainsKey('p6466')) { break }
    Start-Sleep -Milliseconds 100
}
"done, seen: " + (($seen.GetEnumerator() | Sort-Object Value | ForEach-Object { "$($_.Key)=$($_.Value)" }) -join ' ')

