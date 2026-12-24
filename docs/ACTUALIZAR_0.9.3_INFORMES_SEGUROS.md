# Actualizar DragonBase a 0.9.3 · Informes seguros

## Antes de aplicar

1. Detén DragonBase API con `Ctrl+C`.
2. Haz copia de seguridad del código y ejecuta `RESPALDAR_DRAGONBASE.bat`.
3. Conserva `%LOCALAPPDATA%\DragonBase\.env`, `%LOCALAPPDATA%\DragonBase\.venv`, `dragonbase_control` y las bases de los proyectos. No los reemplaces por archivos del ZIP.
4. Extrae `DragonBase_SecureReports_0.9.3.zip` y copia el contenido de `DragonBase_Native_PG19` sobre la carpeta activa.

## Preparar clave maestra y correo

1. Ejecuta `CONFIGURAR_INFORMES_SEGUROS.bat` una sola vez. Conserva y respalda la clave maestra que genera dentro del `.env`; no la compartas.
2. Edita `%LOCALAPPDATA%\DragonBase\.env` y configura `DRAGONBASE_SMTP_HOST`, `DRAGONBASE_SMTP_PORT`, `DRAGONBASE_SMTP_USER`, `DRAGONBASE_SMTP_PASSWORD`, `DRAGONBASE_SMTP_FROM` y `DRAGONBASE_SMTP_SSL`.
3. Configura `DRAGONBASE_PUBLIC_URL` con la URL que el destinatario realmente pueda abrir. `127.0.0.1` solo sirve en la misma computadora; para acceso externo utiliza dominio/HTTPS o una dirección LAN accesible.

## Aplicar la única migración nueva

En SQL Shell (psql), como `postgres`:

```text
\c dragonbase_control postgres
\i 'C:/RUTA/DragonBase/database/migrations/004_secure_report_vault.sql'
```

Ejecuta `004_secure_report_vault.sql` una sola vez. No repitas 001, 002 ni 003.

## Reiniciar y probar

```powershell
.\INICIAR_DRAGONBASE.bat
```

En una segunda PowerShell:

```powershell
.\PRUEBA_PLATAFORMA.bat
```

La suite incluye el recorrido de solicitud protegida, OTP de propietario, envío separado de contraseña y código, descarga de un solo uso y rechazo de reutilización. La prueba integral necesita PostgreSQL 19 disponible y SMTP simulado por la suite; la prueba SMTP real debe verificarse con la configuración del proveedor.

## Flujo del documento

- El propietario recibe un OTP de seis dígitos que vence en 10 minutos y admite cinco intentos.
- Tras verificar, recibe la contraseña AES-256 del PDF.
- El destinatario recibe un código de descarga independiente, válido por 24 horas por defecto o 48 horas máximo, y utilizable una sola vez.
- El PDF incluye emblema, marca de agua, destinatario e ID de informe. La contraseña nunca aparece dentro del archivo.
- La confirmación por correo demuestra control del buzón, no titularidad legal de la empresa.
- La contraseña que abre un PDF descargado no puede expirar ni revocarse en esa copia offline. Para revocación posterior a la descarga se necesita un visor online sin descarga; las capturas de pantalla tampoco pueden impedirse completamente.
