# DragonBase 0.9.3 · Entrega segura de informes

## Flujo de seguridad

1. El administrador genera el informe desde datos del proyecto. El generador aplica las políticas RLS si la solicitud proviene de una API Key pública con una sesión JWT válida.
2. DragonBase cifra el PDF con contraseña AES-256 de alta entropía (32 bytes aleatorios).
3. Además, la copia almacenada en `control.report_vault` se cifra en reposo con AES-256-GCM usando `DRAGONBASE_REPORT_MASTER_KEY`. La clave maestra no se almacena en PostgreSQL.
4. Se envía un código de seis dígitos al correo del propietario declarado. El código vence en 10 minutos y admite un máximo de cinco intentos.
5. Después de verificar el código, DragonBase envía la contraseña de apertura PDF al propietario y un código de descarga independiente al destinatario. Los correos del propietario y del destinatario deben ser distintos para mantener separados los canales. El propietario debe compartir la contraseña PDF por un canal separado.
6. El código de descarga del destinatario dura 24 horas por defecto o 48 horas como máximo y solo puede canjearse una vez. El hash del código se elimina al descargar; el blob cifrado del vault se borra en la misma transacción. Los códigos vencidos se invalidan y los blobs se purgan durante el inicio de la API, al emitir un nuevo informe o al intentar canjear un código vencido.
7. Se registran solicitud, liberación y descarga en `control.audit_logs`.

## Qué protege cada secreto

- **Código de verificación del propietario:** demuestra control del buzón declarado. No demuestra por sí solo la titularidad legal de una empresa.
- **Código de descarga:** autoriza una única descarga del PDF cifrado desde el portal `/report-access`; expira en 24/48 horas y se invalida después del canje.
- **Contraseña AES-256 del PDF:** abre el archivo descargado. Se envía al propietario verificado, nunca se imprime en el PDF ni se guarda en texto plano en la base de control. El propietario la comparte con el destinatario por un canal separado.
- **Clave maestra del vault:** cifra las copias temporales en reposo. Debe mantenerse en `.env`/secret manager y respaldarse separadamente. Si se pierde, los blobs aún no descargados no podrán recuperarse.

## Limitación criptográfica importante

El código de descarga es de un solo uso y expira. **La contraseña PDF no puede expirar ni revocarse en una copia ya descargada**: el estándar PDF aplica el cifrado al archivo y los lectores no consultan el servidor en cada apertura. Si el destinatario comparte tanto el PDF como la contraseña, otra persona podrá abrir esa copia. Para revocación remota posterior a cada apertura se necesita un visor web controlado, sin descarga del PDF; incluso entonces no se pueden impedir capturas de pantalla, fotografías o transcripción.

Las restricciones de copiar/modificar del estándar PDF son una capa disuasoria, no DRM infalible. La protección real combina cifrado AES-256, entrega por canales separados, RLS, minimización de columnas, marcas de agua individualizadas, auditoría y expiración del enlace de descarga.

## Verificación de correo y titularidad

El código verifica que alguien controla el buzón introducido. No valida documentos constitutivos ni demuestra jurídicamente que la persona sea propietaria o representante legal. Para esa garantía sería necesario un proceso KYC/empresa separado, con revisión documental y políticas de retención.

## Configuración Windows

1. Ejecutar `CONFIGURAR_INFORMES_SEGUROS.bat` una sola vez para agregar `DRAGONBASE_REPORT_MASTER_KEY` sin cambiar las credenciales PostgreSQL existentes.
2. Editar `%LOCALAPPDATA%\DragonBase\.env` y completar `DRAGONBASE_SMTP_HOST`, `DRAGONBASE_SMTP_PORT`, `DRAGONBASE_SMTP_USER`, `DRAGONBASE_SMTP_PASSWORD`, `DRAGONBASE_SMTP_FROM` y `DRAGONBASE_SMTP_SSL`.
3. Configurar `DRAGONBASE_PUBLIC_URL` con la dirección HTTPS o LAN accesible por el destinatario. En `127.0.0.1` solo se podrá abrir desde la misma computadora.
4. Ejecutar una vez la migración `database/migrations/004_secure_report_vault.sql` conectado a `dragonbase_control` como `postgres`. No repetir 001–003.
5. Reiniciar DragonBase API.

Ejemplo SMTP (TLS STARTTLS): puerto 587, `DRAGONBASE_SMTP_SSL=false`. Para SMTP SSL, normalmente puerto 465 y `DRAGONBASE_SMTP_SSL=true`. Usa contraseña de aplicación cuando el proveedor lo requiera; nunca la incluyas en el código ni la compartas en el chat.

## Configuración de servidor heredada

La configuración basada en `.env.server` pertenece a una modalidad anterior y no se compila ni distribuye en el pipeline actual de escritorio Windows. Para esta entrega utiliza la configuración local de Windows.
