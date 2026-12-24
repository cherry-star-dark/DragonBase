@echo off
chcp 65001 >nul
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0APLICAR_ACTUALIZACION_INTEGRADA.ps1"
if errorlevel 1 (
  echo.
  echo No se aplico la actualizacion. Revisa el mensaje anterior.
  pause
  exit /b 1
)
echo.
echo Actualizacion integrada terminada.
pause
