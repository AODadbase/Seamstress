@echo off
setlocal EnableExtensions
title Seamstress - Windows build
rem Double-click to build Seamstress on this PC. Output goes to the "dist" folder.
cd /d "%~dp0source" || goto :fail

echo ================================================
echo   Seamstress - Windows build
echo ================================================
echo.

rem ---- 1. Find Python 3.11 / 3.12 / 3.13, install 3.12 automatically if missing ----
call :findpy
if not defined PY (
  echo Python 3.12 not found - installing it for you, about 25 MB, please wait...
  call :installpy
  call :findpy
)
if not defined PY (
  echo [ERROR] Automatic Python install failed.
  goto :fail
)
echo [1/4] Python OK: %PY%

rem ---- 2. Create a clean virtual environment ----
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -c "import sys; sys.exit(0 if (3,11)<=sys.version_info[:2]<=(3,13) else 1)" >nul 2>nul || rmdir /s /q ".venv"
)
if not exist ".venv\Scripts\python.exe" (
  echo [2/4] Creating virtual environment...
  %PY% -m venv .venv || goto :fail
) else (
  echo [2/4] Virtual environment OK
)
set "VPY=%CD%\.venv\Scripts\python.exe"

rem ---- 3. Install dependencies (skipped when nothing changed since last time) ----
set "STAMP=.venv\seamstress-deps.txt"
(type requirements.txt & echo pyinstaller pywebview v2) > "%TEMP%\seamstress-deps-now.txt"
fc /b "%TEMP%\seamstress-deps-now.txt" "%STAMP%" >nul 2>nul
if not errorlevel 1 (
  echo [3/4] Dependencies already installed - skipped
  goto :build
)
echo [3/4] Installing dependencies, this can take a few minutes...
"%VPY%" -m pip install -r requirements.txt || "%VPY%" -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple || goto :pipfail
"%VPY%" -m pip install pyinstaller || "%VPY%" -m pip install pyinstaller -i https://pypi.tuna.tsinghua.edu.cn/simple || goto :pipfail
"%VPY%" -m pip install pywebview || echo [WARN] pywebview failed to install - the app will open in an Edge app window instead.
copy /y "%TEMP%\seamstress-deps-now.txt" "%STAMP%" >nul

:build
rem ---- 4. Build ----
echo [4/4] Building Seamstress.exe ...
"%VPY%" -m PyInstaller --noconfirm --clean --distpath ..\dist --workpath ..\build packaging\Seamstress_win.spec || goto :fail

echo.
echo Build finished. Installing Seamstress for you ...
call "%~dp0Install-Seamstress.bat"
exit /b 0

:pipfail
echo.
echo [ERROR] pip could not install a package. Please screenshot the red text above and send it to Claude.
echo Most common causes: no internet / blocked by proxy. In mainland China you can retry with a mirror:
echo   "%VPY%" -m pip config set global.index-url https://pypi.tuna.tsinghua.edu.cn/simple
:fail
echo.
echo Build failed. Please screenshot this window and send it to Claude.
pause
exit /b 1

rem =================== helpers ===================
:findpy
set "PY="
for %%V in (312 311 313) do (
  if not defined PY if exist "%LocalAppData%\Programs\Python\Python%%V\python.exe" set "PY="%LocalAppData%\Programs\Python\Python%%V\python.exe""
)
for %%V in (3.12 3.11 3.13) do (
  if not defined PY (
    py -%%V -c "import sys" >nul 2>nul && set "PY=py -%%V"
  )
)
if not defined PY (
  python -c "import sys; sys.exit(0 if (3,11)<=sys.version_info[:2]<=(3,13) else 1)" >nul 2>nul && set "PY=python"
)
exit /b 0

:installpy
where winget >nul 2>nul && (
  winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
  if exist "%LocalAppData%\Programs\Python\Python312\python.exe" exit /b 0
)
set "PYEXE=%TEMP%\python-3.12.8-amd64.exe"
echo Downloading Python installer from python.org ...
curl -L --fail -o "%PYEXE%" "https://www.python.org/ftp/python/3.12.8/python-3.12.8-amd64.exe"
if errorlevel 1 (
  echo python.org is slow or blocked, trying a China mirror ...
  curl -L --fail -o "%PYEXE%" "https://registry.npmmirror.com/-/binary/python/3.12.8/python-3.12.8-amd64.exe"
)
if not exist "%PYEXE%" exit /b 1
echo Installing Python 3.12 for the current user, no admin needed ...
start "" /wait "%PYEXE%" /quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1 Include_test=0 Include_doc=0
del "%PYEXE%" >nul 2>nul
exit /b 0
