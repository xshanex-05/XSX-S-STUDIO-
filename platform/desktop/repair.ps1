<#
.SYNOPSIS
  Repair XSX Studio: re-copy all program files from this package,
  remove stale files from older versions, verify hashes + imports.
  User data is preserved. Equivalent to install.ps1 -Repair.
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
