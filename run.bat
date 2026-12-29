@echo off
chcp 65001 >nul
title Y Downloader
cd /d "%~dp0"
set "PY="

rem --- 1) Find a real Python 3 (py launcher first, then python on PATH) ---
py -3 -c "import sys; sys.exit(0 if sys.version_info[0]==3 else 1)" >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if defined PY goto :have_python

python -c "import sys; sys.exit(0 if sys.version_info[0]==3 else 1)" >nul 2>nul
if not errorlevel 1 set "PY=python"
if defined PY goto :have_python

rem --- 2) No Python: try auto-install with winget (built into Windows 10/11) ---
where winget >nul 2>nul
if errorlevel 1 goto :no_python
echo Python pawa jayni. Auto-install hocche, ektu wait korun...
echo Installing Python automatically, please wait...
winget install -e --id Python.Python.3.12 --scope user --accept-source-agreements --accept-package-agreements
echo.

rem --- 3) Re-check after install (PATH may not refresh in this window) ---
py -3 -c "import sys; sys.exit(0 if sys.version_info[0]==3 else 1)" >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if defined PY goto :have_python
if exist "%LocalAppData%\Programs\Python\Python312\python.exe" set PY="%LocalAppData%\Programs\Python\Python312\python.exe"
if defined PY goto :have_python
if exist "%LocalAppData%\Programs\Python\Python313\python.exe" set PY="%LocalAppData%\Programs\Python\Python313\python.exe"
if defined PY goto :have_python
python -c "import sys; sys.exit(0 if sys.version_info[0]==3 else 1)" >nul 2>nul
if not errorlevel 1 set "PY=python"
if defined PY goto :have_python
goto :no_python

:have_python
echo Python pawa geche. Dorkari jinish install/update hocche...
echo Installing/updating requirements (yt-dlp, ffmpeg)...
%PY% -m pip install --upgrade pip
%PY% -m pip install --upgrade -r requirements.txt
if errorlevel 1 goto :pip_failed
echo.
echo Y Downloader khulche... / Starting Y Downloader...
%PY% y_downloader.py
if errorlevel 1 goto :app_failed
exit /b 0

:no_python
echo ============================================================
echo  Python pawa jayni! / Python was not found.
echo.
echo  1. Ei link theke Python install korun:
echo     https://www.python.org/downloads/
echo  2. Install er somoy "Add python.exe to PATH" tick din.
echo  3. Tarpor run.bat abar double-click korun.
echo ============================================================
start "" https://www.python.org/downloads/
pause
exit /b 1

:pip_failed
echo.
echo [ERROR] Requirements install hoyni. Internet check kore
echo run.bat abar chalun. / Check internet and run again.
pause
exit /b 1

:app_failed
echo.
echo [ERROR] App bondho hoye geche. Uporer error ta dekhen.
echo The app closed with an error. See the message above.
pause
exit /b 1
