# Logs when the TV answers ping and each port. -Ip (the TV's address) and -Out (a log file path) are required.
param([Parameter(Mandatory)][string]$Out, [Parameter(Mandatory)][string]$Ip, [int]$Seconds = 14400, [int[]]$Ports = @(5555, 6466, 6467, 8008, 8009))
$ports = $Ports
$ping = New-Object System.Net.NetworkInformation.Ping
"ts,ping_ms,p5555,p6466,p6467,p8008,p8009" | Out-File $Out -Encoding ascii
$end = (Get-Date).AddSeconds($Seconds)
$last = ''
while ((Get-Date) -lt $end) {
    $t0 = Get-Date
    $ms = -1
    try { $r = $ping.Send($Ip, 600); if ($r.Status -eq 'Success') { $ms = $r.RoundtripTime } } catch {}
    $tasks = @()
    foreach ($p in $ports) {
        $c = New-Object System.Net.Sockets.TcpClient
        $tasks += [pscustomobject]@{ c = $c; t = $c.ConnectAsync($Ip, $p) }
    }
    Start-Sleep -Milliseconds 500
    $res = @()
    foreach ($x in $tasks) {
        $ok = ($x.t.IsCompleted -and -not $x.t.IsFaulted -and -not $x.t.IsCanceled -and $x.c.Connected)
        $res += $(if ($ok) { 1 } else { 0 })
        try { $x.c.Close() } catch {}
    }
    $state = "$($ms -ge 0)|" + ($res -join '')
    $line = "{0},{1},{2}" -f (Get-Date -Format 'HH:mm:ss'), $ms, ($res -join ',')
    # log every change, plus a line each 30 s
    if ($state -ne $last -or ((Get-Date).Second % 30) -lt 2) { $line | Out-File $Out -Append -Encoding ascii }
    $last = $state
    $sl = 2000 - ((Get-Date) - $t0).TotalMilliseconds
    if ($sl -gt 0) { Start-Sleep -Milliseconds $sl }
}

