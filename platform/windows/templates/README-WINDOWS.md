# XSX Studio for Windows

Version: see `VERSION` (pinned at build time). Checksums: `SHA256SUMS`
inside this package; the zip itself ships with a `.sha256` sidecar.

> Honesty note: this package was built and structure/checksum-verified
> on Linux. The Windows launch commands below have **NOT been tested
> on a real Windows machine in the build VM** — first run on Windows
> is the test. Report any path/Python issue before trusting it.

## Requirements

- Blender 5.2 (add-on also declares 4.2+ compatibility)
- Python 3.10+ on PATH for the sync server (`py` launcher or `python`)

## Install (zip package)

```powershell
Expand-Archive .\XSX-Studio-0.1.0-windows.zip -DestinationPath .\XSX-Studio
cd .\XSX-Studio\XSX-Studio-0.1.0
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

`install.ps1` copies `xsx_studio\` (add-on) and `xsx\` (core) to
`%APPDATA%\Blender Foundation\Blender\5.2\scripts\addons\` and the
sync server to `%LOCALAPPDATA%\XSXStudio\`. Use
`-BlenderVersion 4.2` etc. for another Blender version.

Then in Blender: Edit > Preferences > Add-ons > enable **XSX Studio**.

## Install (NSIS, optional)

If `makensis` is available, build the installer from the unzipped
package root and run it:

```powershell
makensis .\xsx-studio.nsi
.\XSX-Studio-0.1.0-setup.exe
```

## Launch

Blender with the add-on:

```bat
start-xsx-studio.bat
```

Sync server, localhost dev mode (plain HTTP on loopback only —
labelled `localhost-dev-http`; do not port-forward it):

```bat
launch-sync-server.bat
```

or

```powershell
powershell -ExecutionPolicy Bypass -File .\launch-sync-server.ps1
```

Sync server, HTTPS on the LAN (recommended for pairing a phone):

```powershell
powershell -ExecutionPolicy Bypass -File .\launch-sync-server.ps1 `
    -HostAddress 0.0.0.0 -TlsCert .\cert.pem -TlsKey .\key.pem `
    -BlenderExe "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"
```

The server prints a single-use pairing code (expires in 10 minutes).
Enter it in the client once; the client then uses a bearer token.
Every endpoint — health, projects, assets, renders, exports —
requires that token. Plain HTTP on a LAN address is refused unless
`-AllowInsecureLan` is passed explicitly (dangerous: tokens in clear
text).

Direct Python form (what the launchers run):

```bat
$env:PYTHONPATH = "$PWD\platform\sync"
py -3 -m xsx_sync --host 127.0.0.1 --port 8765 --root .\xsx-sync-data
```

## Verify checksums (PowerShell)

```powershell
Get-FileHash .\XSX-Studio-0.1.0-windows.zip -Algorithm SHA256
# compare with XSX-Studio-0.1.0-windows.zip.sha256
```

## Uninstall

```powershell
powershell -ExecutionPolicy Bypass -File .\uninstall.ps1
```

Project data in `xsx-sync-data\` is kept unless `-RemoveData` is passed.
