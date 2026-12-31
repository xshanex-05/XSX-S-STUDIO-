<#
.SYNOPSIS
  Launch the XSX Studio sync server on Windows.
.EXAMPLE
  # Localhost dev mode (default; phone on same PC / USB tunnel only):
  powershell -ExecutionPolicy Bypass -File .\launch-sync-server.ps1
.EXAMPLE
  # HTTPS on the LAN (recommended for a real phone):
  powershell -ExecutionPolicy Bypass -File .\launch-sync-server.ps1 `
      -HostAddress 0.0.0.0 -TlsCert .\cert.pem -TlsKey .\key.pem
.NOTES
  Requires Python 3.10+ on PATH (`py` launcher or `python`).
  The server prints a single-use pairing code; enter it in the client.
  Plain HTTP on a LAN address is refused unless -AllowInsecureLan is
  passed explicitly (tokens would cross the LAN in clear text).
#>
param(
    [string]$HostAddress = "127.0.0.1",
    [int]$Port = 8765,
    [string]$DataRoot = "",
    [string]$TlsCert = "",
    [string]$TlsKey = "",
    [string]$BlenderExe = "",
    [switch]$AllowInsecureLan
)
$ErrorActionPreference = "Stop"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $DataRoot) { $DataRoot = Join-Path $Here "xsx-sync-data" }
$Python = Get-Command py -ErrorAction SilentlyContinue
if ($Python) { $Exe = "py"; $Pre = @("-3") }
else { $Exe = "python"; $Pre = @() }
$env:PYTHONPATH = "$(Join-Path $Here 'platform\sync');$env:PYTHONPATH"
$Args = @("-m", "xsx_sync", "--host", $HostAddress,
          "--port", "$Port", "--root", $DataRoot)
if ($TlsCert) { $Args += @("--tls-cert", $TlsCert, "--tls-key", $TlsKey) }
if ($BlenderExe) { $Args += @("--blender-exe", $BlenderExe) }
if ($AllowInsecureLan) { $Args += "--allow-insecure-lan" }
Push-Location $Here
try { & $Exe @Pre @Args } finally { Pop-Location }
