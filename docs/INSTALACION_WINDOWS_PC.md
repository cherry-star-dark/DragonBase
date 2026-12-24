# DragonBase PC — Instalación Windows x64 (0.10.0)

## Entrega

El paquete de escritorio se distribuye mediante un instalador Windows Installer `.msi`: `DragonBaseSetup-0.10.0-x64.msi`. No se publica un setup Inno Setup `.exe`. El MSI contiene el launcher gráfico y el código de DragonBase Studio/API.

## Prerrequisitos del equipo de destino

- Windows 10/11 x64.
- PostgreSQL 19 x64 como servicio `postgresql-x64-19`, escuchando en `127.0.0.1:5432`.
- Python 3.15 x64 mediante `py -3.15` (Python Install Manager).
- Las bases y roles de DragonBase preparados según `docs/PRIMERA_CONEXION_PG19.md`.

El MSI instala DragonBase en `C:\Program Files\DragonBase` y solicita permisos de administrador. No instala PostgreSQL ni Python: son prerrequisitos del equipo. En el primer arranque, DragonBase crea el entorno Python en `%LOCALAPPDATA%\DragonBase\.venv` y resuelve dependencias desde `requirements.txt`; por ello el primer inicio necesita Internet. El código instalado queda protegido en Program Files y los datos, secretos, logs, respaldos y runtime escribible permanecen en LocalAppData.

## Instalar

1. Descarga `DragonBase-Windows-MSI-PG19` desde el artefacto de la ejecución exitosa de GitHub Actions.
2. Ejecuta `DragonBaseSetup-0.10.0-x64.msi`.
3. Abre **DragonBase Studio** desde el menú Inicio o el acceso directo.
4. Ejecuta **Configurar DragonBase** si es una instalación nueva o falta `.env`.
5. Abre Studio y valida el estado de PostgreSQL 19.

## Construir localmente

Equipo constructor Windows x64 con Python 3.12 x64, .NET SDK 10 y conexión a Internet. Desde PowerShell en la raíz del repositorio:

```powershell
.\packaging\windows\build-msi.ps1
```

El resultado se genera en `packaging/windows/output/DragonBaseSetup-0.10.0-x64.msi`. La compilación prepara PyInstaller para el launcher y WiX 7 para el MSI.

## GitHub Actions

El workflow `.github/workflows/build dragonbase.yml` primero ejecuta pruebas con PostgreSQL 19 en un runner Windows; el trabajo del MSI depende de que esa integración termine correctamente. Descarga el artefacto `DragonBase-Windows-MSI-PG19`. La preparación del workflow no equivale a un MSI probado en una computadora real.

## Datos y desinstalación

Configuración y secretos: `%LOCALAPPDATA%\DragonBase\.env`. Logs, Storage y backups también quedan fuera de la carpeta de instalación. El MSI es una instalación por equipo (per-machine) en Program Files y requiere elevación de Windows. No debe borrar datos locales ni bases PostgreSQL al desinstalar. Haz respaldos antes de actualizar o desinstalar.
