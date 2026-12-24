# DragonBase · Informes y documentos PDF

## Propósito

El módulo **Informes y documentos** permite generar un PDF descargable a partir de una tabla del proyecto seleccionado. Está orientado a informes de empresa, ejercicios, periodos administrativos y cuatrimestres.

El documento incorpora:

- Emblema actualizado de DragonBase (dos dragones y núcleo de base de datos).
- Organización, título, periodo y resumen ejecutivo proporcionados por el operador.
- Base, proyecto, tabla de origen y columnas incluidas.
- Conteo de registros y, cuando hay campos numéricos, suma, promedio, mínimo y máximo de las filas incluidas.
- Marca de agua diagonal con clasificación, organización, destinatario e identificador único del informe.
- Metadatos PDF, ID del informe y pie de página por hoja.
- Cifrado AES-256-R5 con contraseña de apertura aleatoria y separada. La copia temporal en el vault también se cifra en reposo con AES-256-GCM.
- Verificación de correo del propietario (OTP 10 minutos, máximo cinco intentos), código de descarga del destinatario de un solo uso (24/48 horas) y registro de eventos en `control.audit_logs`.

## Uso desde Studio (flujo seguro 0.9.3)

1. Completa empresa, título, periodo, tabla y columnas.
2. Especifica nombre y correo del propietario de la cuenta.
3. Especifica correo del destinatario. Debe ser distinto al correo del propietario para separar la entrega de la contraseña PDF y el código de descarga.
4. Selecciona vigencia de 24 o 48 horas para el código de descarga.
5. Solicita verificación. El propietario recibe un OTP de seis dígitos que vence en 10 minutos.
6. Confirma el OTP en Studio. DragonBase envía la contraseña de apertura AES-256 al propietario y un código de descarga de un solo uso al destinatario.
7. El destinatario abre `/report-access`, introduce el ID del informe y el código. La descarga es de un solo uso. Después abre el PDF con la contraseña que el propietario le comunica por un canal separado.

El PDF incluye emblema DragonBase, destinatario, marca de agua y su ID. El secreto nunca se imprime dentro del documento. El pie muestra el ID único del informe, que sirve para trazabilidad pero no abre el PDF.

## API

`POST /api/v1/projects/{project_id}/reports/secure/request` (Studio, requiere `X-DragonBase-Key`) o `POST /api/v1/public/{project_id}/reports/secure/request` (requiere API Key con `reports:export`; las claves públicas además requieren JWT).

La verificación del propietario se hace mediante `POST /api/v1/projects/{project_id}/reports/secure/{report_id}/verify-owner` o su variante autenticada `/api/v1/public/{project_id}/reports/secure/{report_id}/verify-owner`.

La descarga de un solo uso se obtiene con `POST /api/v1/public/reports/{report_id}/download`, enviando `{ "access_code": "..." }`. El portal de destinatarios está en `/report-access`.

La exportación inmediata no verificada anterior (`/reports/pdf`) está deshabilitada para no saltarse el nuevo control de entrega. El SDK proporciona `db.reports.requestSecure(payload)`.

## Controles y límites

- La API valida tabla/columnas, bloquea campos de contraseña, token y credenciales, respeta RLS en solicitudes públicas y limita filas.
- El PDF se cifra con contraseña AES-256; el blob temporal se cifra en la base de control con AES-256-GCM y una clave maestra local/de servidor.
- El OTP del propietario vence en 10 minutos; cinco intentos como máximo.
- El código de descarga se genera con 32 bytes aleatorios, se guarda solo como HMAC/hash con contexto y se invalida al canjearlo. Vence en 24 o 48 horas.
- La contraseña PDF permanece válida en copias descargadas; no es posible revocarla remotamente. Para revocación posterior a descarga se requiere un visor web sin descarga.
- La confirmación por correo prueba control del buzón, no titularidad legal de la empresa.
- El SMTP debe configurarse; si falta, el flujo falla de forma cerrada (no entrega un PDF desprotegido).

Consulta `docs/SEGURIDAD_REPORTES_ENCRIPTADOS.md` para el procedimiento y limitaciones completas.

## Dependencias

- ReportLab para la composición del PDF.
- pypdf + cryptography para las restricciones de permisos AES-256-R5.

Ambas dependencias están declaradas en `requirements.txt`.
