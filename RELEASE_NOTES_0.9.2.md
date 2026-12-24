# DragonBase 0.9.2

## Novedades
- Identidad visual actualizada con doble dragón y núcleo de base de datos.
- Nuevo módulo Studio: Informes y documentos.
- Exportación PDF con branding DragonBase, periodo, resumen, tabla de datos e indicadores numéricos.
- Marca de agua individualizada con clasificación, destinatario e ID del informe.
- Restricciones PDF AES-256-R5 para desalentar extracción/copia/edición, con impresión permitida.
- Auditoría de generación con SHA-256.
- Exportación pública mediante alcance `reports:export`, JWT requerido para llaves públicas y RLS aplicado a la selección de filas.
- SDK JavaScript `reports.generate(payload)`.
- CI incluye pruebas unitarias PDF y la prueba de exportación pública con aislamiento RLS.

## Sin cambio de base de control
No se requiere migración SQL nueva. La auditoría utiliza `control.audit_logs`.

## Pendiente antes de release final
- Ejecutar la integración completa en PostgreSQL 19 local/CI.
- Compilar instalador `.exe` desde el runner Windows.
- Construir y probar la imagen Docker en runner Linux.
- Probar instalación limpia y restauración de backup.
