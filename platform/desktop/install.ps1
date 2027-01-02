<#
.SYNOPSIS
  Install or repair XSX Studio for the current user (no admin rights).

.DESCRIPTION
  Copies the WHOLE package -- xsx, studio_addon, animation,
  platform\sync and platform\desktop -- from the extracted zip root
  into %LOCALAPPDATA%\Programs\XSXStudio, preserving layout.
  User data lives separately in %LOCALAPPDATA%\XSXStudio and is
  never touched by install/repair/uninstall (unless uninstall is
  run with -PurgeData).

  Requires Python 3.10+ with Tkinter. Pillow is checked and, unless
  -SkipDeps is given, installed with pip --user when missing.
  Blender is optional (3D backend) and only detected, never bundled.
#>
[CmdletBinding()]
param(
    [string]$Dest = "$env:LOCALAPPDATA\Programs\XSXStudio",
    [string]$DataDir = "$env:LOCALAPPDATA\XSXStudio",
    [string]$Python = "",
    [switch]$Repair,
    [switch]$SkipDeps
)
$ErrorActionPreference = "Stop"

# --- locate package root: this script lives in platform\desktop ---
$root = $null
foreach ($candidate in @($PSScriptRoot, (Join-Path $PSScriptRoot "..\.."))) {
    $resolved = [System.IO.Path]::GetFullPath($candidate)
    if ((Test-Path (Join-Path $resolved "xsx\__init__.py")) -and
        (Test-Path (Join-Path $resolved "platform\desktop"))) {
        $root = $resolved; break
    }
}
if (-not $root) {
    throw "Package root not found. Extract the XSX Studio zip fully, then run platform\desktop\install.ps1 from inside it."
}
foreach ($tree in @("xsx", "studio_addon", "animation", "platform\sync", "platform\desktop")) {
    if (-not (Test-Path (Join-Path $root $tree))) {
        throw "Package is incomplete: missing $tree under $root. Re-extract the zip."
    }
}

# --- path guards, before any side effect (pip install included) ---
# Data must stay separate from program files so repair/uninstall can
# preserve projects; neither may contain the package source.
$destFull = [System.IO.Path]::GetFullPath($Dest).TrimEnd("\")
$dataFull = [System.IO.Path]::GetFullPath($DataDir).TrimEnd("\")
foreach ($pair in @(@($destFull, $dataFull), @($dataFull, $destFull),
                    @($destFull, $root), @($root, $destFull))) {
    if ($pair[0] -eq $pair[1] -or $pair[0].StartsWith($pair[1] + "\")) {
        throw "Install, data and package folders must not contain each other (Dest=$Dest, DataDir=$DataDir, package=$root)."
    }
}

# --- detect Python 3.10+ ---
function Resolve-Python {
    param([string]$Explicit)
    $candidates = @()
    if ($Explicit) { $candidates += $Explicit }
    if ($env:XSX_PYTHON) { $candidates += $env:XSX_PYTHON }
    $candidates += @("py", "python", "python3")
    foreach ($candidate in $candidates) {
        $exe = $null
        if (Test-Path $candidate) { $exe = $candidate }
        else {
            $cmd = Get-Command $candidate -ErrorAction SilentlyContinue
            if ($cmd) { $exe = $cmd.Source }
        }
        if (-not $exe) { continue }
        try {
            if ([System.IO.Path]::GetFileNameWithoutExtension($exe) -eq "py") {
                $real = (& $exe -3 -c "import sys; print(sys.executable)" 2>$null | Select-Object -Last 1)
                if ($real -and (Test-Path $real)) { $exe = $real.Trim() }
            }
            $version = (& $exe -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null | Select-Object -Last 1)
            if ($version -and ([version]$version.Trim() -ge [version]"3.10")) {
                return $exe
            }
            Write-Warning "Skipping $exe (Python $version, need 3.10+)."
        } catch { Write-Warning "Skipping $candidate : $_" }
    }
    return $null
}

$pythonExe = Resolve-Python -Explicit $Python
if (-not $pythonExe) {
    throw "Python 3.10+ not found. Install Python from https://www.python.org/downloads/ (tick 'Add python.exe to PATH' and the Tcl/Tk component), then re-run install.ps1."
}
Write-Host "Python: $pythonExe"

& $pythonExe -c "import tkinter" 2>$null
if ($LASTEXITCODE -ne 0) {
    throw "Tkinter is missing from $pythonExe. Reinstall Python with the 'Tcl/Tk and IDLE' component enabled."
}

# --- Pillow (PNG render/export): tested range, not just present ---
$pillowVersion = (& $pythonExe -c "import PIL; print(PIL.__version__)" 2>$null | Select-Object -Last 1)
$pillowOk = $false
if ($pillowVersion) {
    try {
        $v = [version]$pillowVersion.Trim()
        $pillowOk = ($v -ge [version]"10.1") -and ($v -lt [version]"11.0")
        if (-not $pillowOk) {
            Write-Warning "Pillow $pillowVersion is outside the tested range Pillow>=10.1,<11; render output is unverified on this version."
        }
    } catch { $pillowOk = $false }
}
if (-not $pillowVersion) {
    if ($SkipDeps) {
        Write-Warning "Pillow missing and -SkipDeps given: PNG render/export will fail until you run: `"$pythonExe`" -m pip install --user `"Pillow>=10.1,<11`""
    } else {
        Write-Host "Installing Pillow for the current user..."
        & $pythonExe -m pip install --user "Pillow>=10.1,<11"
        & $pythonExe -c "import PIL" 2>$null
        if ($LASTEXITCODE -ne 0) {
            Write-Warning "Pillow install did not succeed (offline?). The editor still runs; PNG render/export needs: `"$pythonExe`" -m pip install --user `"Pillow>=10.1,<11`""
        }
    }
}

# --- Blender (optional 3D backend): detect only ---
$blender = $env:XSX_BLENDER
if (-not $blender) {
    $cmd = Get-Command blender -ErrorAction SilentlyContinue
    if ($cmd) { $blender = $cmd.Source }
}
if (-not $blender) {
    $found = Get-ChildItem "$env:ProgramFiles\Blender Foundation\Blender *\blender.exe" -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending | Select-Object -First 1
    if ($found) { $blender = $found.FullName }
}
if ($blender -and (Test-Path $blender)) {
    Write-Host "Blender: $blender"
} else {
    Write-Warning "Blender not found (optional 3D backend). Install Blender 5.2 or set XSX_BLENDER; the 2D editor works without it."
}

# --- ffmpeg + ffprobe (MP4 export + validation): detect only ---
$ffmpeg = $env:XSX_FFMPEG
if (-not $ffmpeg) {
    $cmd = Get-Command ffmpeg -ErrorAction SilentlyContinue
    if ($cmd) { $ffmpeg = $cmd.Source }
}
$ffprobe = $null
if ($ffmpeg) {
    $sibling = Join-Path (Split-Path $ffmpeg) "ffprobe.exe"
    if (Test-Path $sibling) { $ffprobe = $sibling }
}
if (-not $ffprobe) {
    $cmd = Get-Command ffprobe -ErrorAction SilentlyContinue
    if ($cmd) { $ffprobe = $cmd.Source }
}
if ($ffmpeg -and $ffprobe) {
    Write-Host "ffmpeg: $ffmpeg"
    Write-Host "ffprobe: $ffprobe"
} else {
    Write-Warning "ffmpeg/ffprobe not found: MP4 export and export validation will fail until ffmpeg is installed and on PATH (or XSX_FFMPEG is set). The editor and PNG sequence render work without it."
}

# --- copy + verify via the stdlib-only installer core ---
$installer = Join-Path $root "platform\desktop\xsx_desktop\installer.py"
$mode = if ($Repair) { "repair" } else { "install" }
& $pythonExe $installer $mode --source $root --dest $Dest --data $DataDir --python $pythonExe
if ($LASTEXITCODE -ne 0) { throw "XSX Studio $mode failed (see output above)." }

Write-Host ""
Write-Host "XSX Studio installed to $Dest"
Write-Host "User data (preserved on repair/uninstall): $DataDir"
Write-Host "Launch: $Dest\XSX-Studio.cmd"
