<#
.SYNOPSIS
  Uninstall XSX Studio program files for the current user.

.DESCRIPTION
  Removes only the files listed in the install manifest inside
  %LOCALAPPDATA%\Programs\XSXStudio. User data in
  %LOCALAPPDATA%\XSXStudio (recent projects, settings, projects)
  and any unknown files in the install folder are PRESERVED unless
  -PurgeData is explicitly given (data folder only).
#>
[CmdletBinding()]
param(
    [string]$Dest = "$env:LOCALAPPDATA\Programs\XSXStudio",
    [string]$DataDir = "$env:LOCALAPPDATA\XSXStudio",
    [switch]$PurgeData
)
$ErrorActionPreference = "Stop"

$manifestPath = Join-Path $Dest ".xsx-install-manifest.json"
if (-not (Test-Path $manifestPath)) {
    throw "No XSX Studio install manifest in $Dest; refusing to delete an unknown folder."
}

# Prefer the installer core (same logic the tests cover).
$installer = Join-Path $Dest "platform\desktop\xsx_desktop\installer.py"
$pythonExe = $null
foreach ($candidate in @($env:XSX_PYTHON, "py", "python", "python3")) {
    if (-not $candidate) { continue }
    if (Test-Path $candidate) { $pythonExe = $candidate; break }
    $cmd = Get-Command $candidate -ErrorAction SilentlyContinue
    if ($cmd) { $pythonExe = $cmd.Source; break }
}
if ($pythonExe -and (Test-Path $installer)) {
    $args = @($installer, "uninstall", "--dest", $Dest, "--data", $DataDir)
    if ($PurgeData) { $args += "--purge-data" }
    if ([System.IO.Path]::GetFileNameWithoutExtension($pythonExe) -eq "py") {
        & $pythonExe -3 @args
    } else {
        & $pythonExe @args
    }
    if ($LASTEXITCODE -ne 0) { throw "Uninstall failed (see output above)." }
} else {
    # Fallback without Python: remove manifest-listed files only.
    Write-Warning "Python/installer core unavailable; using manifest fallback."
    $manifest = Get-Content $manifestPath -Raw | ConvertFrom-Json
    foreach ($rel in $manifest.files.PSObject.Properties.Name) {
        $path = Join-Path $Dest ($rel -replace "/", "\")
        if (Test-Path $path) { Remove-Item $path -Force }
    }
    foreach ($name in @("XSX-Studio.cmd", "xsx-studio.sh", ".xsx-install-manifest.json")) {
        $path = Join-Path $Dest $name
        if (Test-Path $path) { Remove-Item $path -Force }
    }
    Get-ChildItem $Dest -Directory -Recurse |
        Sort-Object { $_.FullName.Length } -Descending |
        ForEach-Object {
            if (-not (Get-ChildItem $_.FullName)) { Remove-Item $_.FullName -Force }
        }
    if ((Test-Path $Dest) -and -not (Get-ChildItem $Dest)) {
        Remove-Item $Dest -Force
    }
    if ($PurgeData -and (Test-Path $DataDir)) {
        Remove-Item $DataDir -Recurse -Force
    }
}

if ($PurgeData) {
    Write-Host "XSX Studio uninstalled and user data purged ($DataDir)."
} else {
    Write-Host "XSX Studio program files removed. User data preserved in $DataDir (re-run with -PurgeData to delete it)."
}
