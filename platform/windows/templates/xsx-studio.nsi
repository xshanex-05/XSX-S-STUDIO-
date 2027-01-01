; XSX Studio Windows installer (NSIS source).
; Build (on Windows or Linux with NSIS installed), from the unzipped
; package root so the payload folders sit next to this script:
;   makensis xsx-studio.nsi
; Produces XSX-Studio-<version>-setup.exe.  The zip package built by
; platform/windows/build_windows_package.py always includes this
; source; the .exe is only produced when makensis is available.
Unicode True
!include "MUI2.nsh"
!include "LogicLib.nsh"

!ifndef XSX_VERSION
  !define XSX_VERSION "0.1.0"
!endif
Name "XSX Studio ${XSX_VERSION}"
OutFile "XSX-Studio-${XSX_VERSION}-setup.exe"
InstallDir "$LOCALAPPDATA\XSXStudio"
RequestExecutionLevel user
SetCompressor /SOLID lzma

!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Section "XSX Studio"
  SetOutPath "$INSTDIR"
  File /r "platform"
  File /r "xsx"
  File /r "xsx_studio"
  File "install.ps1" "uninstall.ps1" "launch-sync-server.ps1"
  File "launch-sync-server.bat" "start-xsx-studio.bat"
  File "README-WINDOWS.md" "VERSION" "SHA256SUMS"
  CreateDirectory "$INSTDIR\xsx-sync-data"
  ; Copy add-on + core into Blender's user addons folder via the
  ; same install.ps1 the zip package uses (single source of truth).
  ExecWait 'powershell -ExecutionPolicy Bypass -File "$INSTDIR\install.ps1" -InstallRoot "$INSTDIR"' $0
  ${If} $0 != 0
    MessageBox MB_ICONSTOP "XSX Studio install script failed (exit $0). Blender add-on may not be installed."
    Abort
  ${EndIf}
  CreateShortcut "$DESKTOP\XSX Studio Sync Server.lnk" \
      "$INSTDIR\launch-sync-server.bat"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
SectionEnd

Section "Uninstall"
  ExecWait 'powershell -ExecutionPolicy Bypass -File "$INSTDIR\uninstall.ps1" -InstallRoot "$INSTDIR"' $0
  ${If} $0 != 0
    MessageBox MB_ICONEXCLAMATION "XSX Studio uninstall script reported exit $0; continuing cleanup."
  ${EndIf}
  Delete "$DESKTOP\XSX Studio Sync Server.lnk"
  RMDir /r "$INSTDIR\platform"
  RMDir /r "$INSTDIR\xsx"
  RMDir /r "$INSTDIR\xsx_studio"
  Delete "$INSTDIR\install.ps1" "$INSTDIR\uninstall.ps1"
  Delete "$INSTDIR\launch-sync-server.ps1"
  Delete "$INSTDIR\launch-sync-server.bat"
  Delete "$INSTDIR\start-xsx-studio.bat"
  Delete "$INSTDIR\README-WINDOWS.md" "$INSTDIR\VERSION"
  Delete "$INSTDIR\SHA256SUMS" "$INSTDIR\Uninstall.exe"
  ; xsx-sync-data (projects) is intentionally kept.
  RMDir "$INSTDIR"
SectionEnd
