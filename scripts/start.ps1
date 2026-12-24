# Compatibilidad: el arranque oficial ya no utiliza Docker Desktop.
$ErrorActionPreference = 'Stop'
& (Join-Path $PSScriptRoot 'start-native.ps1')
exit $LASTEXITCODE
