@echo off
rem XSX Studio sync server - localhost dev mode (plain HTTP, loopback only).
rem For LAN/HTTPS use launch-sync-server.ps1 with -TlsCert/-TlsKey.
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%~dp0platform\sync;%PYTHONPATH%"
where py >nul 2>nul
if %ERRORLEVEL%==0 (
  py -3 -m xsx_sync --host 127.0.0.1 --port 8765 --root "%~dp0xsx-sync-data" %*
) else (
  python -m xsx_sync --host 127.0.0.1 --port 8765 --root "%~dp0xsx-sync-data" %*
)
endlocal
