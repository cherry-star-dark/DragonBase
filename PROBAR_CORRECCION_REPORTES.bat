@echo off
chcp 65001 >nul
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\run-secure-reports-fix-validation.ps1"
set RESULT=%ERRORLEVEL%
echo.
if "%RESULT%"=="0" (
  echo Validacion terminada. Revisa reportes_pruebas.
) else (
  echo Hubo fallos o pruebas omitidas. Revisa el registro en reportes_pruebas.
)
pause
exit /b %RESULT%
