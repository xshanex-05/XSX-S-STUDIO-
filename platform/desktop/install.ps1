$ErrorActionPreference="Stop"
$dest="$env:LOCALAPPDATA\XSXStudio"
New-Item -ItemType Directory -Force $dest|Out-Null
Copy-Item -Recurse -Force "$PSScriptRoot\*" $dest
@"
@echo off
set PYTHONPATH=%LOCALAPPDATA%\XSXStudio;%LOCALAPPDATA%\XSXStudio\platform\desktop
python -m xsx_desktop.app
"@|Set-Content "$dest\XSX-Studio.cmd"
Write-Host "Installed XSX Studio to $dest. Python 3.11+ required; Blender optional."
