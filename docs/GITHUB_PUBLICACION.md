# Publicar DragonBase 0.10.0 en GitHub

## Antes de subir

1. Revisa `git status` y confirma que no haya `.env`, `.env.txt`, dumps, claves o backups.
2. Conserva únicamente `.env.example` y `.env.server.example` como plantillas sin secretos.
3. Ejecuta la validación local: `python scripts/validate_project.py`, `python -m pytest -q tests`, `python -m compileall -q app tests`, `node --check frontend/dragonbase-bridge.js` y `node --check frontend/dragonbase-modules.js`.
4. No uses los secretos que aparecieron en archivos compartidos; rótalos antes de operar con el repositorio.

## Subir cambios

Desde PowerShell en la carpeta del repositorio, después de configurar el remoto de tu propio repositorio:

```powershell
git status
git add -A
git status
git commit -m "DragonBase 0.10.0: Studio funcional y MSI Windows"
git push origin main
```

Comprueba que el repositorio remoto realmente use la rama `main`; si tu rama principal se llama `master`, adapta el último comando.

## Obtener el MSI

En GitHub abre **Actions**, selecciona `DragonBase PostgreSQL 19 - Windows only`, espera a que termine el job backend y después el job MSI, y descarga el artefacto `DragonBase-Windows-MSI-PG19`. No publiques el MSI hasta probarlo en una instalación limpia de Windows.

Para crear una publicación descargable, crea y sube una etiqueta de versión después de revisar el artefacto:

```powershell
git tag v0.10.0
git push origin v0.10.0
```

Cuando el workflow de esa etiqueta termine correctamente, publicará un GitHub Release con `DragonBaseSetup-0.10.0-x64.msi`.

## Seguridad de GitHub

Nunca pegues secretos en Issues, Actions logs ni commits. Si se expuso un token, contraseña SMTP o clave de base de datos, revócalo/rotalo en el servicio correspondiente. La clave maestra de informes requiere conservar acceso a la clave anterior para descifrar informes ya almacenados antes de reemplazarla.
