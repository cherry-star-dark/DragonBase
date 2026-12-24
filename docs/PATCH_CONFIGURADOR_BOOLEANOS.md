# Corrección del configurador PostgreSQL 19

## Qué ocurrió

El configurador concatenaba columnas booleanas de PostgreSQL directamente en una cadena. PostgreSQL devuelve `true` / `false` al convertir booleanos a texto, pero la validación PowerShell esperaba `t` / `f`. Por eso rechazaba cuentas válidas, aunque los permisos fueran correctos.

## Corrección

`scripts/configure-native.ps1` ahora normaliza cada booleano explícitamente con `CASE WHEN ... THEN 't' ELSE 'f' END`, tanto para `dragonbase_app` como para `dragonbase_provisioner`, y recorta espacios de la salida antes de validarla.

## Aplicación en Windows

1. Cierra el configurador si sigue abierto.
2. Reemplaza `scripts\configure-native.ps1` dentro de tu carpeta extraída por el archivo actualizado de este paquete.
3. Ejecuta `CONFIGURAR_DRAGONBASE.bat` de nuevo.
4. Introduce las contraseñas ya existentes de `dragonbase_app` y `dragonbase_provisioner`. No necesitas cambiar ninguna contraseña ni ejecutar otra vez las migraciones SQL.
5. El configurador debe validar ambas cuentas y guardar `%LOCALAPPDATA%\DragonBase\.env`.

No compartas `.env` ni lo subas a GitHub.
