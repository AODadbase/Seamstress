@echo off
setlocal EnableExtensions
title Seamstress - uninstall
set "APPDIR=%LocalAppData%\Programs\Seamstress"

rem Run from a temp copy so the install folder (and this file) can be deleted
if /i not "%~1"=="--from-temp" (
  copy /y "%~f0" "%TEMP%\Seamstress-Uninstall.bat" >nul
  start "" "%TEMP%\Seamstress-Uninstall.bat" --from-temp
  exit /b 0
)

echo ================================================
echo   Uninstall Seamstress
echo ================================================
echo.
choice /c YN /m "Remove Seamstress from this PC"
if errorlevel 2 exit /b 0

echo [1/5] Closing Seamstress (it restores LoL's in-game music on exit) ...
curl -s -m 3 -X POST -H "Content-Type: application/json" -d "{}" http://127.0.0.1:47231/api/quit >nul 2>nul
timeout /t 3 /nobreak >nul
taskkill /im Seamstress.exe /f >nul 2>nul
timeout /t 1 /nobreak >nul

echo [2/5] Removing program files ...
if exist "%APPDIR%" rmdir /s /q "%APPDIR%"

echo [3/5] Removing shortcuts ...
powershell -NoProfile -Command "foreach($p in @([Environment]::GetFolderPath('Programs'),[Environment]::GetFolderPath('Desktop'))){ Remove-Item -LiteralPath (Join-Path $p 'Seamstress.lnk') -ErrorAction SilentlyContinue }"

echo [4/5] Removing registry entries ...
reg delete "HKCU\Software\Classes\seamstress" /f >nul 2>nul
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\Seamstress" /f >nul 2>nul

echo [5/5] Looking for the Seamstress Pengu plugin ...
powershell -NoProfile -Command "$roots=@($env:USERPROFILE,'C:\','D:\') | Where-Object { Test-Path $_ }; foreach($r in $roots){ Get-ChildItem -LiteralPath $r -Directory -Recurse -Depth 4 -Filter 'plugins' -ErrorAction SilentlyContinue | ForEach-Object { $d=Join-Path $_.FullName 'seamstress'; $js=Join-Path $d 'index.js'; if((Test-Path $js) -and (Select-String -LiteralPath $js -Pattern 'Seamstress' -Quiet)){ Remove-Item -LiteralPath $d -Recurse -Force; Write-Host ('  removed ' + $d) } } }"

echo.
set "DATA=%USERPROFILE%\Music\Seamstress"
if exist "%DATA%" (
  echo Your settings and music files are in:
  echo   %DATA%
  choice /c YN /m "Delete them too? Press N to keep them"
  if not errorlevel 2 (
    rmdir /s /q "%DATA%"
    echo   deleted.
  ) else (
    echo   kept.
  )
)
if exist "%LocalAppData%\Seamstress" rmdir /s /q "%LocalAppData%\Seamstress"

echo.
echo Seamstress has been removed.
echo Note: if the LoL client was closed, re-enable "Music" in the game's sound settings yourself.
pause
(goto) 2>nul & del "%~f0"
