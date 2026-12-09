<#
.SYNOPSIS
  One-command update of the package on your Home Assistant server: runs Apply-FrescoConfig.ps1,
  copies the configured package into <config>\packages\, checks the configuration through the
  HA API and reloads the entities. The dashboard cannot be pushed from a file, so its configured
  YAML is put on the clipboard for the Raw configuration editor.
.EXAMPLE
  # once: add two optional keys to fresco_config.json (the git-ignored file Apply-FrescoConfig.ps1 reads)
  #   "ha_config_dir": "\\homeassistant.local\config",
  #   "ha_url": "http://homeassistant.local:8123"
  # and put a long-lived access token (HA profile page > Security) in the environment:
  $env:FRESCO_HA_TOKEN = '<token>'
  powershell -ExecutionPolicy Bypass -File .\scripts\Deploy-Fresco.ps1
.NOTES
  -HaConfigDir  the HA configuration directory (default: "ha_config_dir" in fresco_config.json)
  -HaUrl        base URL of HA (default: "ha_url" in fresco_config.json). Without it, or without the
                token, the script only copies the file and tells you to check and reload by hand.
  -NoReload     copy only; skip the configuration check and the reloads
  The previous package is kept next to the new one as fresco_art.yaml.bak.
  SETUP.md section 11 says to restart if an update adds a new helper; the script reminds you at the end.
#>
param(
    [string]$ConfigPath = '',
    [string]$HaConfigDir = '',
    [string]$HaUrl = '',
    [switch]$NoReload
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if (-not $ConfigPath) { $ConfigPath = Join-Path $root 'fresco_config.json' }

$cfg = Get-Content -LiteralPath $ConfigPath -Raw -Encoding UTF8 | ConvertFrom-Json
function Get-CfgValue([string]$name) {
    if ($cfg.PSObject.Properties.Name -contains $name) { return ([string]$cfg.$name).Trim() }
    return ''
}
if (-not $HaConfigDir) { $HaConfigDir = Get-CfgValue 'ha_config_dir' }
if (-not $HaUrl) { $HaUrl = Get-CfgValue 'ha_url' }
if (-not $HaConfigDir) { throw "No HA config directory: pass -HaConfigDir or set ""ha_config_dir"" in $ConfigPath." }
if (-not (Test-Path -LiteralPath $HaConfigDir)) { throw "HA config directory not reachable: $HaConfigDir" }

# 1. Configure the repo files into build\
$build = Join-Path $root 'build'
& (Join-Path $PSScriptRoot 'Apply-FrescoConfig.ps1') -ConfigPath $ConfigPath -OutDir $build | Out-Host

# 2. Copy the package, keeping the previous one as .bak
$src = Join-Path $build 'packages\fresco_art.yaml'
$dstDir = Join-Path $HaConfigDir 'packages'
$dst = Join-Path $dstDir 'fresco_art.yaml'
New-Item -ItemType Directory -Force $dstDir | Out-Null
$changed = $true
if (Test-Path -LiteralPath $dst) {
    $changed = (Get-FileHash -LiteralPath $src).Hash -ne (Get-FileHash -LiteralPath $dst).Hash
    if ($changed) { Copy-Item -LiteralPath $dst -Destination "$dst.bak" -Force }
}
if ($changed) { Copy-Item -LiteralPath $src -Destination $dst -Force; Write-Output "Copied the package to $dst" }
else { Write-Output "The package on the server is already up to date." }

# 3. Dashboard: clipboard, for the Raw configuration editor
Get-Content -LiteralPath (Join-Path $build 'dashboard_fresco.yaml') -Raw -Encoding UTF8 | Set-Clipboard
Write-Output 'Dashboard YAML is on the clipboard: Fresco dashboard > pencil > three dots > Raw configuration editor > paste > Save.'

# 4. Check configuration and reload through the HA API
$token = $env:FRESCO_HA_TOKEN
if ($NoReload -or -not $HaUrl -or -not $token) {
    Write-Output 'Not calling HA (no -HaUrl / FRESCO_HA_TOKEN, or -NoReload). Developer tools > YAML > Check configuration, then reload Template entities, Automations, Scripts and the input helpers.'
    return
}
$HaUrl = $HaUrl.TrimEnd('/')
$headers = @{ Authorization = "Bearer $token" }
function Invoke-Ha([string]$path) {
    Invoke-RestMethod -Method Post -Uri "$HaUrl$path" -Headers $headers -ContentType 'application/json' -Body '{}'
}

$check = Invoke-Ha '/api/config/core/check_config'
if ($check.result -ne 'valid') {
    Write-Error "HA says the configuration is invalid, nothing was reloaded: $($check.errors)`nRestore the old package from $dst.bak if you need to."
    return
}
Write-Output 'Configuration check: valid.'

foreach ($domain in 'template', 'automation', 'script', 'input_boolean', 'input_number', 'input_text', 'input_select', 'input_datetime') {
    try { Invoke-Ha "/api/services/$domain/reload" | Out-Null; Write-Output "Reloaded $domain." }
    catch { Write-Warning "Reload of $domain failed: $($_.Exception.Message)" }
}
Write-Output 'Done. If this update added a new helper, restart Home Assistant (SETUP.md section 11).'
