@echo off
chcp 65001 >nul
setlocal
set "ENVFILE=%LOCALAPPDATA%\DragonBase\.env"
if not exist "%ENVFILE%" (echo No existe configuracion local. Ejecuta CONFIGURAR_DRAGONBASE.bat. & pause & exit /b 1)
findstr /B "DRAGONBASE_ADMIN_KEY=" "%ENVFILE%"
echo.
echo Esta llave solo debe usarse en DragonBase Studio local. No la compartas ni la publiques.
pause
endlocal
