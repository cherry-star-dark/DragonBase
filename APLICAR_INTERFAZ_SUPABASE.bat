@echo off
title DragonBase - Actualizar interfaz
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0APLICAR_INTERFAZ_SUPABASE.ps1"
if errorlevel 1 (
  echo.
  echo La actualizacion no se completo. Revisa el mensaje anterior.
) else (
  echo.
  echo Actualizacion aplicada.
)
pause
