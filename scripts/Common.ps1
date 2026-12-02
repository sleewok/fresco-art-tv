# Shared helpers for the Fresco adb scripts. Dot-source this file; do not run it.
Set-StrictMode -Version Latest

$script:ProjectRoot = Split-Path -Parent $PSScriptRoot

function Get-AdbPath {
    # Always the extracted copy under tools\, never whatever is first on PATH.
    $adb = Join-Path $script:ProjectRoot 'tools\platform-tools\adb.exe'
    if (-not (Test-Path -LiteralPath $adb)) {
        throw "adb.exe not found at $adb. Extract platform-tools into tools\platform-tools first."
    }
    $sig = Get-AuthenticodeSignature -LiteralPath $adb
    if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'Google LLC') {
        throw "adb.exe signature check failed (status: $($sig.Status)). Refusing to run it."
    }
    return $adb
}

function Connect-Fresco {
    param([Parameter(Mandatory)][string]$TvIp, [int]$Port = 5555)
    $adb = Get-AdbPath
    $serial = "${TvIp}:${Port}"
    $out = & $adb connect $serial | Out-String
    if ($out -notmatch 'connected to') {
        throw "adb connect failed: $($out.Trim()). Is Network debugging on, and is the IP current?"
    }
    $state = (& $adb -s $serial get-state | Out-String).Trim()
    if ($state -ne 'device') {
        throw "TV state is '$state'. If 'unauthorized', accept the 'Allow USB debugging' prompt on the TV and retry."
    }
    return $serial
}

function Invoke-FrescoShell {
    param(
        [Parameter(Mandatory)][string]$Serial,
        [Parameter(Mandatory)][string]$Command
    )
    $adb = Get-AdbPath
    # Output is returned as one string per line.
    $lines = & $adb -s $Serial shell $Command
    if ($LASTEXITCODE -ne 0) { throw "adb shell failed ($LASTEXITCODE): $Command" }
    return @($lines)
}

function Get-ResultsDir {
    $dir = Join-Path $script:ProjectRoot 'results'
    New-Item -ItemType Directory -Force $dir | Out-Null
    return $dir
}
