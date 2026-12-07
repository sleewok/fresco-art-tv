<#
.SYNOPSIS
  Writes configured copies of the package and the dashboard: the seven placeholder entity
  ids are replaced by the ids in a small JSON file. Offline only: it reads two files from
  this repo and writes two files into -OutDir. It never contacts Home Assistant or the TV
  and never changes the files in homeassistant\.
.EXAMPLE
  Copy-Item fresco_config.example.json fresco_config.json   # then edit the ids in it
  powershell -ExecutionPolicy Bypass -File .\scripts\Apply-FrescoConfig.ps1
  # -> build\packages\fresco_art.yaml and build\dashboard_fresco.yaml
.NOTES
  JSON keys (all seven; a key left out keeps its placeholder, with a warning):
    motion, lux, battery, tv_remote_player, tv_remote, tv_adb_player, notify
  The placeholders and what each one is are described in the CONFIG block at the top of
  homeassistant\packages\fresco_art.yaml and in docs\CONFIG-POINTS.md.
#>
param(
    [string]$ConfigPath = '',
    [string]$OutDir = ''
)

Set-StrictMode -Version Latest
$root = Split-Path -Parent $PSScriptRoot
if (-not $ConfigPath) { $ConfigPath = Join-Path $root 'fresco_config.json' }
if (-not $OutDir) { $OutDir = Join-Path $root 'build' }

# key -> placeholder id used in the repo files. None is the start of another.
$placeholders = [ordered]@{
    motion           = 'binary_sensor.your_motion_sensor'
    lux              = 'sensor.your_lux_sensor'
    battery          = 'sensor.your_battery_sensor'
    tv_remote_player = 'media_player.your_tv_remote_player'
    tv_remote        = 'remote.your_tv_remote'
    tv_adb_player    = 'media_player.your_tv_adb_player'
    notify           = 'notify.your_phone_notify'
}
$domainOf = @{ motion = 'binary_sensor'; lux = 'sensor'; battery = 'sensor'; tv_remote_player = 'media_player'; tv_remote = 'remote'; tv_adb_player = 'media_player'; notify = 'notify' }

if (-not (Test-Path -LiteralPath $ConfigPath)) {
    throw "Config file not found: $ConfigPath. Copy fresco_config.example.json to fresco_config.json and edit the ids."
}
$cfg = Get-Content -LiteralPath $ConfigPath -Raw -Encoding UTF8 | ConvertFrom-Json

$utf8 = New-Object System.Text.UTF8Encoding($false)
$sources = @(
    @{ From = Join-Path $root 'homeassistant\packages\fresco_art.yaml'; To = Join-Path $OutDir 'packages\fresco_art.yaml' },
    @{ From = Join-Path $root 'homeassistant\dashboard_fresco.yaml'; To = Join-Path $OutDir 'dashboard_fresco.yaml' }
)
$texts = @{}
foreach ($s in $sources) { $texts[$s.From] = [System.IO.File]::ReadAllText($s.From, $utf8) }

foreach ($key in $placeholders.Keys) {
    $value = $null
    if ($cfg.PSObject.Properties.Name -contains $key) { $value = [string]$cfg.$key }
    if ([string]::IsNullOrWhiteSpace($value)) {
        Write-Warning "No '$key' in the config: the placeholder $($placeholders[$key]) stays."
        continue
    }
    $value = $value.Trim()
    if ($value -cnotmatch ('^' + $domainOf[$key] + '\.[a-z0-9_]+$')) {
        throw "'$key' must look like $($domainOf[$key]).some_name (lower case), got: $value"
    }
    foreach ($s in $sources) {
        $texts[$s.From] = $texts[$s.From].Replace($placeholders[$key], $value)
    }
}

foreach ($s in $sources) {
    New-Item -ItemType Directory -Force (Split-Path -Parent $s.To) | Out-Null
    [System.IO.File]::WriteAllText($s.To, $texts[$s.From], $utf8)
    Write-Output "Wrote $($s.To)"
}
Write-Output "Done. Copy build\packages\fresco_art.yaml to <config>\packages\ yourself; this script deploys nothing."
