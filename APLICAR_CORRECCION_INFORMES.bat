@echo off
chcp 65001 >nul
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0APLICAR_CORRECCION_INFORMES.ps1"
set RESULT=%ERRORLEVEL%
echo.
if "%RESULT%"=="0" (
  echo Correccion aplicada. Reinicia DragonBase antes de probar.
) else (
  echo La correccion no se completo. Revisa el mensaje anterior; los archivos se restauran si ocurre un error.
)
pause
exit /b %RESULT%
