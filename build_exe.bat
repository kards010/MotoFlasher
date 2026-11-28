@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0"
set "APP_NAME=MotoFlasher_by_Kards"
set "ENTRY_SCRIPT=motoflasher.py"
set "STAGE_DIR=dist_build_v1_2_3_dev"
set "OUT_DIR=dist"

echo =========================================================
echo MotoFlasher by Kards v1.2.3-dev - manual stock relock - Windows build
echo =========================================================
if not exist "%ENTRY_SCRIPT%" (
    echo [ERROR] Missing %ENTRY_SCRIPT%.
    goto :fail
)
set "PY_CMD="
python -c "import sys; assert (3,10) <= sys.version_info; import tkinter" >nul 2>nul && set "PY_CMD=python"
if not defined PY_CMD (
    py -3 -c "import sys; assert (3,10) <= sys.version_info; import tkinter" >nul 2>nul && set "PY_CMD=py -3"
)
if not defined PY_CMD (
    echo [ERROR] Install Python 3.10 or newer with Tcl/Tk support.
    goto :fail
)
%PY_CMD% --version
%PY_CMD% -m py_compile "%ENTRY_SCRIPT%"
if errorlevel 1 goto :fail
if exist "test_motoflasher.py" (
    %PY_CMD% -m unittest -v test_motoflasher
    if errorlevel 1 goto :fail
)
%PY_CMD% -c "import PyInstaller; assert (6,21) <= tuple(map(int,PyInstaller.__version__.split('.')[:2]))" >nul 2>nul
if errorlevel 1 (
    echo [INFO] Installing compatible PyInstaller 6.21 or newer...
    %PY_CMD% -m pip install --upgrade "pyinstaller>=6.21,<7"
    if errorlevel 1 goto :fail
)
rem Preserve the supplied assets; no remote downloads or Pillow required.
if not exist "motoflasher.ico" if exist "%OUT_DIR%\motoflasher.ico" copy /y "%OUT_DIR%\motoflasher.ico" "motoflasher.ico" >nul
if not exist "moto_logo.png" if exist "%OUT_DIR%\moto_logo.png" copy /y "%OUT_DIR%\moto_logo.png" "moto_logo.png" >nul
set "ICON_ARG="
set "PNG_ARG="
set "ICO_DATA="
if exist "motoflasher.ico" set "ICON_ARG=--icon=motoflasher.ico"
if exist "motoflasher.ico" set "ICO_DATA=--add-data=motoflasher.ico;."
if exist "moto_logo.png" set "PNG_ARG=--add-data=moto_logo.png;."
if not exist "motoflasher.ico" echo [WARN] No icon found; using default icon.
if not exist "moto_logo.png" echo [WARN] No logo found; using app fallback.

%PY_CMD% -m PyInstaller --noconfirm --clean --onefile --windowed --distpath "%STAGE_DIR%" --workpath "build_v1_2_3_dev" --name "%APP_NAME%" %ICON_ARG% %ICO_DATA% %PNG_ARG% "%ENTRY_SCRIPT%"
if errorlevel 1 goto :fail
if not exist "%STAGE_DIR%\%APP_NAME%.exe" goto :fail
if not exist "%OUT_DIR%" mkdir "%OUT_DIR%"
if not exist "%OUT_DIR%" goto :fail
rem Copy to a temporary sibling first. Do not destroy a previous working EXE.
copy /y "%STAGE_DIR%\%APP_NAME%.exe" "%OUT_DIR%\%APP_NAME%.new" >nul
if errorlevel 1 goto :copyfail
move /y "%OUT_DIR%\%APP_NAME%.new" "%OUT_DIR%\%APP_NAME%.exe" >nul
if errorlevel 1 goto :copyfail
if not exist "%OUT_DIR%\%APP_NAME%.exe" goto :copyfail
if exist "motoflasher.ico" copy /y "motoflasher.ico" "%OUT_DIR%\motoflasher.ico" >nul
if exist "moto_logo.png" copy /y "moto_logo.png" "%OUT_DIR%\moto_logo.png" >nul
echo.
echo BUILD SUCCESSFUL: %OUT_DIR%\%APP_NAME%.exe
echo Keep your ADB and Fastboot platform-tools available on PATH or alongside the EXE.
pause
exit /b 0

:copyfail
echo [ERROR] Could not replace EXE. Close any running MotoFlasher instance.
echo The new build remains in %STAGE_DIR%\%APP_NAME%.exe.
:fail
echo [ERROR] Build not installed. Review the output above.
pause
exit /b 1
