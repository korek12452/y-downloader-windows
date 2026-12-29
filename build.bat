@echo off
chcp 65001 >nul
title Y Downloader - Build EXE
cd /d "%~dp0"
set "PY="

echo ============================================
echo   Y Downloader Windows EXE banano hocche...
echo   Prothombar 3-5 minute lagte pare.
echo ============================================
echo.

rem --- Find a real Python 3 (py launcher first, then python on PATH) ---
py -3 -c "import sys; sys.exit(0 if sys.version_info[0]==3 else 1)" >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if defined PY goto :have_python
python -c "import sys; sys.exit(0 if sys.version_info[0]==3 else 1)" >nul 2>nul
if not errorlevel 1 set "PY=python"
if defined PY goto :have_python
if exist "%LocalAppData%\Programs\Python\Python312\python.exe" set PY="%LocalAppData%\Programs\Python\Python312\python.exe"
if defined PY goto :have_python
if exist "%LocalAppData%\Programs\Python\Python313\python.exe" set PY="%LocalAppData%\Programs\Python\Python313\python.exe"
if defined PY goto :have_python

echo ============================================================
echo  [ERROR] Python pawa jayni! / Python was not found.
echo  Age run.bat chalun - oita Python auto-install kore debe.
echo  Na hole: https://www.python.org/downloads/
echo  Install er somoy "Add python.exe to PATH" tick din.
echo ============================================================
pause
exit /b 1

:have_python
%PY% -m pip install --upgrade pip
%PY% -m pip install --upgrade -r requirements.txt pyinstaller
if errorlevel 1 goto :pip_failed
echo.
echo EXE banano hocche... / Building EXE...
%PY% -m PyInstaller --onefile --windowed --name "Y Downloader" --collect-all yt_dlp --collect-all curl_cffi --collect-all yt_dlp_plugins --collect-all imageio_ffmpeg y_downloader.py
echo.
if exist "dist\Y Downloader.exe" goto :built
echo [ERROR] EXE banano jayni - uporer error dekhen.
echo Could not build the EXE. See the error above.
pause
exit /b 1

:built
echo ============================================
echo   Shofol! Apnar EXE toiri / Success! EXE ready:
echo   dist\Y Downloader.exe
echo   Ei file jekono Windows PC-te cholbe,
echo   Python lagbe na.
echo ============================================
start "" explorer "dist"
pause
exit /b 0

:pip_failed
echo.
echo [ERROR] Requirements install hoyni. Internet check kore
echo build.bat abar chalun. / Check internet and run again.
pause
exit /b 1
