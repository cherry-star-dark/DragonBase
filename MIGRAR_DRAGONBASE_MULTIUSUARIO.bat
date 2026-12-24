@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\migrate-multiuser.ps1"
if errorlevel 1 (
  echo.
  echo ERROR: No se pudo aplicar la migracion multiusuario.
  pause
  exit /b 1
)
echo.
pause
