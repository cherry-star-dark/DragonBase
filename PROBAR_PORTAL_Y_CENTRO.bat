@echo off
chcp 65001 >nul
echo Esta comprobacion ejecuta la suite del proyecto, el validador estructural y las verificaciones JavaScript.
echo Los resultados se guardan en la carpeta reportes_pruebas de DragonBase.
echo Las pruebas omitidas no se consideran aprobadas.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\run-integrated-validation.ps1"
set RESULT=%ERRORLEVEL%
echo.
if "%RESULT%"=="0" (
  echo Validacion principal terminada. Revisa el ultimo informe de reportes_pruebas.
) else (
  echo La validacion registro un fallo o no pudo completarse. Revisa reportes_pruebas.
)
pause
exit /b %RESULT%
