$ErrorActionPreference = "Stop"

Write-Host ""
Write-Host "DRAGONBASE - ACTUALIZACION DE INTERFAZ INSPIRADA EN SUPABASE" -ForegroundColor Cyan
Write-Host "Este parche solo reemplaza el HTML del Studio y el codigo fuente del lanzador."
Write-Host "No modifica PostgreSQL, datos, migraciones, .env ni credenciales."
Write-Host ""

$defaultPath = Join-Path $env:USERPROFILE "Downloads\DragonBase_PostgreSQL19_Native_Integration\DragonBase_Native_PG19"
$target = Read-Host "Ruta raiz de DragonBase [$defaultPath]"
if ([string]::IsNullOrWhiteSpace($target)) { $target = $defaultPath }
$target = [Environment]::ExpandEnvironmentVariables($target.Trim('"'))

$required = @(
    "app\main.py",
    "frontend\DragonBase.html",
    "packaging\windows\launcher.py"
)
foreach ($relative in $required) {
    if (-not (Test-Path (Join-Path $target $relative) -PathType Leaf)) {
        throw "No parece una carpeta valida de DragonBase: falta $relative"
    }
}

$files = @(
    "frontend\DragonBase.html",
    "packaging\windows\launcher.py"
)
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$backupRoot = Join-Path $target "backups\interfaz-supabase-$stamp"
New-Item -ItemType Directory -Force -Path $backupRoot | Out-Null

foreach ($relative in $files) {
    $source = Join-Path $PSScriptRoot $relative
    $destination = Join-Path $target $relative
    $backup = Join-Path $backupRoot $relative

    if (-not (Test-Path $source -PathType Leaf)) {
        throw "No se encontro el archivo del parche: $source"
    }

    New-Item -ItemType Directory -Force -Path (Split-Path $backup -Parent) | Out-Null
    Copy-Item -LiteralPath $destination -Destination $backup -Force
    Copy-Item -LiteralPath $source -Destination $destination -Force
    Write-Host "Actualizado: $relative" -ForegroundColor Green
}

Write-Host ""
Write-Host "Interfaz actualizada correctamente." -ForegroundColor Green
Write-Host "Respaldos anteriores: $backupRoot"
Write-Host ""
Write-Host "Siguiente paso:"
Write-Host "1. Reinicia DragonBase API."
Write-Host "2. Abre Studio y pulsa Ctrl+F5."
Write-Host "3. Para que el lanzador EXE cambie visualmente, recompila DragonBaseLauncher.exe desde el nuevo packaging\windows\launcher.py y vuelve a generar el instalador."
Write-Host ""
