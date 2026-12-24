# DragonBase 0.9.3 · Secure Reports

- Reemplaza la descarga PDF inmediata por flujo de aprobación del propietario por correo.
- PDF con contraseña AES-256 aleatoria; contraseña al propietario verificado.
- Blob temporal cifrado AES-256-GCM en `control.report_vault`.
- Código al destinatario de un solo uso, 24 horas por defecto o 48 horas máximo.
- El hash del código y la copia cifrada se consumen/limpian al descargar.
- Se añadió el portal `/report-access`, auditoría de solicitudes/liberaciones/descargas y revocación previa a canje.
- Nueva migración `004_secure_report_vault.sql`.
- SMTP es obligatorio para el flujo protegido; no hay modo de desarrollo que revele OTPs o claves en el Studio.
- Se conserva explícitamente la limitación: la contraseña de un PDF ya descargado no puede expirar ni revocarse offline.
- Se exige correo distinto para propietario y destinatario; el correo del propietario recibe la clave PDF y el del destinatario el código de descarga.
- El OTP del propietario vence en 10 minutos; cinco intentos fallidos invalidan la solicitud y borran el blob del vault.
- La limpieza de códigos y blobs vencidos también se ejecuta al iniciar la API y al solicitar nuevos informes.
