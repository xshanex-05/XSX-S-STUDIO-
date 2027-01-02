<#
.SYNOPSIS
  Repair XSX Studio: re-copy all program files from this package,
  remove stale files from older versions, verify the package
  manifest, installed hashes + imports, and re-check Python,
  Tkinter, Pillow, Blender and ffmpeg/ffprobe.  User data and
  projects in the data folder are preserved, as are unknown files
  in the install folder.  Equivalent to install.ps1 -Repair.
#>
[CmdletBinding()]
param(
    [string]$Dest = "$env:LOCALAPPDATA\Programs\XSXStudio",
    [string]$DataDir = "$env:LOCALAPPDATA\XSXStudio",
    [string]$Python = "",
    [switch]$SkipDeps
)
$ErrorActionPreference = "Stop"
& (Join-Path $PSScriptRoot "install.ps1") -Dest $Dest -DataDir $DataDir `
    -Python $Python -Repair -SkipDeps:$SkipDeps
