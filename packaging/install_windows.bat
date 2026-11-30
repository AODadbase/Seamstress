@echo off
setlocal EnableExtensions
title Seamstress - install
rem Installs dist\Seamstress into your user folder and creates Start menu + Desktop shortcuts. No admin needed.
set "SRC="
rem Look for the built app next to this file, one level down, or one level up
for %%D in ("%~dp0dist\Seamstress" "%~dp0Seamstress-Windows\dist\Seamstress" "%~dp0..\dist\Seamstress") do (
  if not defined SRC if exist "%%~D\Seamstress.exe" set "SRC=%%~fD"
)
if not defined SRC (
  for /f "delims=" %%F in ('dir /s /b "%~dp0Seamstress.exe" 2^>nul ^| findstr /i "\\dist\\Seamstress\\Seamstress.exe"') do if not defined SRC set "SRC=%%~dpF"
)
if defined SRC if "%SRC:~-1%"=="\" set "SRC=%SRC:~0,-1%"
set "DEST=%LocalAppData%\Programs\Seamstress"
if not defined SRC (
  echo [ERROR] Could not find dist\Seamstress\Seamstress.exe.
  echo Put this file inside the Seamstress-Windows folder, next to Build-Seamstress.bat, and run it again.
  pause
  exit /b 1
)
taskkill /im Seamstress.exe /f >nul 2>nul
echo Found: %SRC%
echo Copying Seamstress to %DEST% ...
robocopy "%SRC%" "%DEST%" /MIR /NFL /NDL /NJH /NJS /NP >nul
if errorlevel 8 (
  echo [ERROR] Copy failed.
  pause
  exit /b 1
)
copy /y "%~dp0Uninstall-Seamstress.bat" "%DEST%\Uninstall-Seamstress.bat" >nul 2>nul
set "UK=HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\Seamstress"
reg add "%UK%" /v DisplayName /d "Seamstress" /f >nul
reg add "%UK%" /v DisplayIcon /d "%DEST%\Seamstress.exe" /f >nul
reg add "%UK%" /v Publisher /d "Seamstress" /f >nul
reg add "%UK%" /v InstallLocation /d "%DEST%" /f >nul
reg add "%UK%" /v UninstallString /d "\"%DEST%\Uninstall-Seamstress.bat\"" /f >nul
reg add "%UK%" /v NoModify /t REG_DWORD /d 1 /f >nul
reg add "%UK%" /v NoRepair /t REG_DWORD /d 1 /f >nul
echo Creating shortcuts ...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=New-Object -ComObject WScript.Shell; foreach($p in @([Environment]::GetFolderPath('Programs'),[Environment]::GetFolderPath('Desktop'))){ $l=$s.CreateShortcut((Join-Path $p 'Seamstress.lnk')); $l.TargetPath='%DEST%\Seamstress.exe'; $l.WorkingDirectory='%DEST%'; $l.IconLocation='%DEST%\Seamstress.exe,0'; $l.Save() }"
reg add "HKCU\Software\Classes\seamstress" /ve /d "URL:Seamstress" /f >nul
reg add "HKCU\Software\Classes\seamstress" /v "URL Protocol" /d "" /f >nul
reg add "HKCU\Software\Classes\seamstress\shell\open\command" /ve /d "\"%DEST%\Seamstress.exe\" \"%%1\"" /f >nul
echo.
echo DONE. Seamstress is installed. Open it from the Desktop or Start menu.
echo To remove it later: Settings - Apps - Seamstress, or run Uninstall-Seamstress.bat in %DEST%
start "" "%DEST%\Seamstress.exe"
pause
exit /b 0
