# DragonBase — limpieza del repositorio desde GitHub (sin terminal)

Este parche corrige el fallo `test_release_package_has_no_machine_secrets_or_stale_archives` sin desactivar ni modificar las pruebas.

## Qué elimina

Al ejecutarse manualmente, el workflow elimina del repositorio:
- Archivos `.env`, `.env.txt`, `.env.server` y variantes `.env.*` que no sean `.env.example` ni `.env.server.example`.
- El archivo archivado `.github.zip`.
- Todos los archivos con extensión `.bak`.

También asegura que `.gitignore` excluya secretos, `.bak` y archivos ZIP generados. No elimina archivos fuente actuales ni plantillas `.env.example`.

## Cómo instalarlo usando solo GitHub.com

1. Descarga `DragonBase_GitHub_Web_Cleanup.zip` y extrae su contenido en tu computadora.
2. Abre el repositorio DragonBase en GitHub.com y cambia a la rama en la que aparece el fallo de Actions.
3. Entra en la carpeta `.github/workflows`. Si no existe, créala con **Add file → Create new file**.
4. Sube el archivo `cleanup-release-artifacts.yml` a esa carpeta. La ruta final debe ser exactamente:
   `.github/workflows/cleanup-release-artifacts.yml`
5. Confirma el cambio en la misma rama.
6. Abre la pestaña **Actions** y selecciona **Clean DragonBase release artifacts**.
7. Pulsa **Run workflow**, selecciona la rama correcta y escribe exactamente `CLEAN` en el campo de confirmación.
8. Ejecuta el workflow. El job limpiará los archivos, hará un commit de las eliminaciones y después ejecutará `scripts/validate_project.py` y `tests/test_studio_capabilities_contract.py`.

## Permisos necesarios

En **Settings → Actions → General → Workflow permissions**, el repositorio debe permitir `Read and write permissions`. Si la rama tiene protección que prohíbe commits de GitHub Actions, el paso de `git push` fallará; en ese caso usa la alternativa manual descrita abajo.

## Alternativa manual, también sin terminal

En GitHub.com, elimina los archivos marcados por el test uno por uno usando **Delete file**:
- `.github.zip`
- Todos los archivos `*.bak` (incluidos los de `app/`, `docs/`, `frontend/`, `scripts/` y `tests/`).
- Cualquier `.env`, `.env.txt`, `.env.server` o `.env.*` que no sea plantilla.

Haz el commit de las eliminaciones y vuelve a ejecutar el workflow de pruebas.

## Seguridad

La limpieza del repositorio no borra `%LOCALAPPDATA%\\DragonBase\\.env` de tu PC porque GitHub Actions solo trabaja dentro del checkout remoto. No subas ese archivo ni pegues secretos en Issues o conversaciones. Si un archivo con credenciales reales estuvo publicado, considera esas credenciales expuestas y rótalas. No sustituyas directamente la clave maestra de informes cifrados sin un plan para los documentos existentes.

## Qué no hace este parche

- No modifica la prueba `test_studio_capabilities_contract.py`.
- No oculta el fallo ni cambia el criterio de seguridad.
- No toca tablas, migraciones, proyectos ni datos PostgreSQL.
- No modifica la aplicación local ni elimina tu `.env` local.
