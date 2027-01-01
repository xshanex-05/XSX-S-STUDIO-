<#
.SYNOPSIS
  Install XSX Studio (Blender add-on + xsx core + sync server) on Windows.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\install.ps1
  powershell -ExecutionPolicy Bypass -File .\install.ps1 -BlenderVersion 5.2
.NOTES
  Copies the add-on to
    %APPDATA%\Blender Foundation\Blender\<version>\scripts\addons\xsx_studio
  and the xsx core next to it (so `import xsx` works inside Blender),
  and the sync server to %LOCALAPPDATA%\XSXStudio\sync.
  Does NOT open firewall ports and does NOT enable insecure LAN mode.
#>
param(
    [string]$BlenderVersion = "5.2",
    [string]$InstallRoot = "$env:LOCALAPPDATA\XSXStudio"
)
$ErrorActionPreference = "Stop"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path

$AddonDest = Join-Path $env:APPDATA `
    "Blender Foundation\Blender\$BlenderVersion\scripts\addons"
New-Item -ItemType Directory -Force -Path $AddonDest | Out-Null
foreach ($Name in @("xsx_studio", "xsx")) {
    $Src = Join-Path $Here $Name
    if (-not (Test-Path $Src)) { throw "package is missing $Name\" }
    $Dest = Join-Path $AddonDest $Name
    if (Test-Path $Dest) { Remove-Item -Recurse -Force $Dest }
    Copy-Item -Recurse $Src $Dest
    Write-Host "installed $Name -> $Dest"
}

New-Item -ItemType Directory -Force -Path $InstallRoot | Out-Null
foreach ($Name in @("platform", "launch-sync-server.ps1",
                    "launch-sync-server.bat", "start-xsx-studio.bat",
                    "uninstall.ps1", "README-WINDOWS.md", "VERSION",
                    "SHA256SUMS")) {
    $Src = Join-Path $Here $Name
    $DestPath = Join-Path $InstallRoot $Name
    if (Test-Path $Src) {
        # NSIS flow: payload already lives in InstallRoot; copying a
        # path onto itself errors under ErrorActionPreference=Stop.
        $SrcFull = [IO.Path]::GetFullPath($Src)
        $DestFull = [IO.Path]::GetFullPath($DestPath)
        if ($SrcFull -ne $DestFull) {
            Copy-Item -Recurse -Force $Src $DestPath
        }
    }
}
New-Item -ItemType Directory -Force `
    -Path (Join-Path $InstallRoot "xsx-sync-data") | Out-Null
Write-Host "sync server -> $InstallRoot"
Write-Host ""
Write-Host "Next steps:"
Write-Host "  1. Open Blender > Edit > Preferences > Add-ons, enable 'XSX Studio'."
Write-Host "  2. Start the sync server (localhost dev mode):"
Write-Host "       powershell -ExecutionPolicy Bypass -File `"$InstallRoot\launch-sync-server.ps1`""
Write-Host "  3. Pair your phone with the printed pairing code."
