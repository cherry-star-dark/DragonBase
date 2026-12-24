# Actualizar DragonBase a 0.9.2 · Identidad y reportes

## Antes de copiar

1. Detén DragonBase API con `Ctrl+C` desde su ventana de PowerShell.
2. Haz una copia de seguridad de la carpeta actual de código.
3. Conserva `%LOCALAPPDATA%\DragonBase\.env` y el entorno `%LOCALAPPDATA%\DragonBase\.venv`. No las reemplaces por archivos del ZIP.
4. Conserva todas las bases PostgreSQL, especialmente `dragonbase_control` y las bases de tus proyectos.

## Aplicar

Extrae `DragonBase_Reports_Module_0.9.2.zip` y copia el contenido de `DragonBase_Native_PG19` sobre la carpeta actual, aceptando reemplazar los archivos de código.

No hay una migración SQL nueva para el módulo de informes: utiliza `control.audit_logs` existente. No ejecutes de nuevo las migraciones 001, 002 ni 003.

## Reiniciar

```powershell
Set-Location "C:\ruta\a\DragonBase_Native_PG19"
.\INICIAR_DRAGONBASE.bat
```

Abre Studio, selecciona un proyecto y entra en **Operación → Informes y documentos**.

## Validar PDF localmente

```powershell
.\PRUEBA_PLATAFORMA.bat
```

La suite incluye una prueba de generación PDF, permisos, auditoría y exportación con RLS para dos usuarios distintos. Usa el PostgreSQL local y crea un proyecto temporal de integración que se limpia al terminar.

## Permisos para aplicaciones externas

Al crear una Public API Key, concede explícitamente `reports:export`. La exportación pública requiere además una sesión JWT válida. La marca de agua usa el nombre/correo de la identidad autenticada, y las consultas están sujetas a RLS. No incluyas nunca una Service API Key en código de navegador.
