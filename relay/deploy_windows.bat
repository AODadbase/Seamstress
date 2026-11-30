@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Seamstress party-sync relay: deploy to your own Cloudflare account ===
where node >nul 2>nul
if errorlevel 1 (
  echo Node.js is required. Installing it with winget...
  winget install -e --id OpenJS.NodeJS.LTS --accept-source-agreements --accept-package-agreements
  echo.
  echo Node.js installed. Close this window and double-click deploy_windows.bat again.
  pause
  exit /b
)
echo A browser window will open: sign in to Cloudflare (a free account is enough) and allow Wrangler.
call npx --yes wrangler@3 login
if errorlevel 1 goto fail
call npx --yes wrangler@3 deploy
if errorlevel 1 goto fail
echo.
echo Done. Copy the https://seamstress-relay.....workers.dev address above into
echo Seamstress  Settings ^> Party sync ^> Relay address. Your party members paste the same address.
pause
exit /b
:fail
echo Deploy failed. Scroll up for the error message.
pause
