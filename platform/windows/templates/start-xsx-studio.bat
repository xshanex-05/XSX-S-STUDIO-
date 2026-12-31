@echo off
rem Start Blender with the XSX Studio add-on registered.
rem Set BLENDER_EXE if Blender is not in the default install location.
setlocal
if "%BLENDER_EXE%"=="" set "BLENDER_EXE=C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"
if not exist "%BLENDER_EXE%" (
  echo Blender not found at "%BLENDER_EXE%".
  echo Set BLENDER_EXE to your blender.exe path and retry.
  pause
  exit /b 1
)
"%BLENDER_EXE%" --python-expr "import addon_utils; addon_utils.enable('xsx_studio', default_set=True)"
endlocal
