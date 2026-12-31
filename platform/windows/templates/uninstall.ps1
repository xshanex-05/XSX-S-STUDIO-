<# Remove XSX Studio add-on/core and sync server. Project data in
   xsx-sync-data is KEPT unless -RemoveData is passed. #>
param(
    [string]$BlenderVersion = "5.2",
    [string]$InstallRoot = "$env:LOCALAPPDATA\XSXStudio",
    [switch]$RemoveData
)
$ErrorActionPreference = "Stop"
$AddonDest = Join-Path $env:APPDATA `
    "Blender Foundation\Blender\$BlenderVersion\scripts\addons"
foreach ($Name in @("xsx_studio", "xsx")) {
    $Dest = Join-Path $AddonDest $Name
    if (Test-Path $Dest) { Remove-Item -Recurse -Force $Dest }
}
if (Test-Path $InstallRoot) {
    if ($RemoveData) {
        Remove-Item -Recurse -Force $InstallRoot
    } else {
        Get-ChildItem $InstallRoot |
            Where-Object { $_.Name -ne "xsx-sync-data" } |
            Remove-Item -Recurse -Force
        Write-Host "kept project data: $InstallRoot\xsx-sync-data"
    }
}
Write-Host "XSX Studio uninstalled."
