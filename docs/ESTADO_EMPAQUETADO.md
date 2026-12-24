# Estado del empaquetado DragonBase 0.10.0

## Entrega objetivo

- Windows x64: MSI de Windows Installer compilado con WiX Toolset 7.
- Archivo esperado: `DragonBaseSetup-0.10.0-x64.msi`.
- El MSI x64 de alcance por equipo instala el launcher gráfico, API Python, Studio HTML/JS, SDK, scripts y documentación bajo Program Files. El runtime Python escribible, `.env`, logs, Storage y backups permanecen en LocalAppData.
- PostgreSQL 19 x64 y Python 3.15 x64 son prerrequisitos externos y no van embebidos en el MSI.

## Alcance de instalación

El MSI utiliza `Scope="perMachine"`, se instala en `Program Files` y requiere permiso de administrador. Esta elección permite instalar la aplicación como software Windows convencional y evita que el proceso API intente escribir su entorno Python dentro de una carpeta protegida. `.venv` se crea en `%LOCALAPPDATA%\DragonBase\.venv`.

## Compilación

`packaging/windows/build-msi.ps1` compila `DragonBaseLauncher.exe` internamente como aplicación de escritorio, prepara un staging limpio y genera el paquete `.msi` mediante `packaging/windows/DragonBase.wxs`. El artefacto de instalación ofrecido al usuario es el `.msi`, no el ejecutable interno del launcher.

GitHub Actions usa `windows-latest`, Python 3.12 x64 para PyInstaller y .NET SDK 10 para WiX 7. El job del instalador depende de que pasen las pruebas unitarias y de integración PostgreSQL 19.

## Validaciones no equivalentes

- Las pruebas Python/Node y el validador de proyecto comprueban el código fuente en el runner.
- La generación real del MSI solo se confirma cuando existe el artefacto tras una ejecución satisfactoria de GitHub Actions o compilación local Windows.
- Una instalación limpia, actualización y desinstalación deben probarse en Windows 10/11 antes de una distribución general.
- La firma Authenticode del MSI queda pendiente; sin firmar, Windows puede mostrar aviso de editor desconocido.

## Exclusión de secretos

El repositorio y el staging MSI no deben incluir `.env`, `.env.txt`, archivos `.env.*` locales, contraseñas, claves maestras, dumps de producción, `.venv`, cachés ni archivos `.bak`. Solo se permiten `.env.example` y `.env.server.example` como plantillas.
