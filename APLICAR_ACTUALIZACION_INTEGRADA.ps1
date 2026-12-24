$ErrorActionPreference = 'Stop'
$PackageRoot = $PSScriptRoot
$DefaultRoot = 'C:\Users\Leona\Downloads\DragonBase_Native_PG19\DragonBase_Native_PG19'
$InputRoot = Read-Host "Carpeta principal de DragonBase (Enter para usar: $DefaultRoot)"
$ProjectRoot = if ([string]::IsNullOrWhiteSpace($InputRoot)) { $DefaultRoot } else { $InputRoot.Trim().Trim('"') }

# Confirm that this is the existing DragonBase project before touching any file.
$RequiredRootFiles = @(
    'frontend\DragonBase.html',
    'frontend\dragonbase-bridge.js',
    'frontend\dragonbase-modules.js',
    'frontend\platform.html',
    'app\main.py',
    'scripts\validate_project.py'
)
foreach ($relative in $RequiredRootFiles) {
    if (-not (Test-Path -LiteralPath (Join-Path $ProjectRoot $relative) -PathType Leaf)) {
        throw "No encontré '$relative' en: $ProjectRoot. No se aplicó ningún archivo. Pega la carpeta raíz de DragonBase."
    }
}

# The latest frontend files include BOTH the Portal multiusuario integration
# and the Activities & Tests module. All payload files are checked before copying.
$Files = @(
    'frontend\DragonBase.html',
    'frontend\dragonbase-bridge.js',
    'frontend\dragonbase-modules.js',
    'docs\PORTAL_MULTIUSUARIO_Y_PRUEBAS.md',
    'docs\CENTRO_ACTIVIDADES_Y_PRUEBAS.md',
    'docs\RESULTADO_VALIDACION_CENTRO_PRUEBAS.txt',
    'docs\ACTUALIZACION_INTEGRADA.md',
    'docs\RESULTADOS_Y_LIMITES.md',
    'tests\test_platform_portal_contract.py',
    'tests\test_activities_tests_ui.py',
    'scripts\run-integrated-validation.ps1',
    'PROBAR_PORTAL_Y_CENTRO.bat'
)
foreach ($relative in $Files) {
    if (-not (Test-Path -LiteralPath (Join-Path $PackageRoot $relative) -PathType Leaf)) {
        throw "El ZIP está incompleto: falta '$relative'. No se aplicó ningún archivo."
    }
}

$Stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$Installed = New-Object System.Collections.Generic.List[string]
$BackupMap = @{}
try {
    foreach ($relative in $Files) {
        $source = Join-Path $PackageRoot $relative
        $destination = Join-Path $ProjectRoot $relative
        $parent = Split-Path -Parent $destination
        New-Item -ItemType Directory -Force -Path $parent | Out-Null

        if (Test-Path -LiteralPath $destination -PathType Leaf) {
            $backup = $destination + '.' + $Stamp + '.bak'
            Copy-Item -LiteralPath $destination -Destination $backup -Force
            $BackupMap[$destination] = $backup
        }
        $Installed.Add($destination)
        Copy-Item -LiteralPath $source -Destination $destination -Force
        Write-Host "Actualizado: $relative" -ForegroundColor Green
    }
}
catch {
    Write-Host 'Ocurrió un problema. Se intentará restaurar cada archivo que ya se hubiera reemplazado.' -ForegroundColor Red
    for ($i = $Installed.Count - 1; $i -ge 0; $i--) {
        $destination = $Installed[$i]
        if ($BackupMap.ContainsKey($destination) -and (Test-Path -LiteralPath $BackupMap[$destination])) {
            Copy-Item -LiteralPath $BackupMap[$destination] -Destination $destination -Force
        } elseif (Test-Path -LiteralPath $destination) {
            Remove-Item -LiteralPath $destination -Force
        }
    }
    throw
}

$Report = @"
DragonBase - Actualización integrada: Portal multiusuario + Centro de actividades y pruebas
Fecha: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')
Carpeta: $ProjectRoot
Archivos instalados: $($Files.Count)
Respaldos: se crearon archivos .bak antes de reemplazar archivos existentes.
Base de datos, migraciones, credenciales, secretos y datos: sin cambios.
"@
Set-Content -LiteralPath (Join-Path $ProjectRoot 'PORTAL_Y_CENTRO_PRUEBAS_APLICADO.txt') -Value $Report -Encoding UTF8
Write-Host ''
Write-Host 'Actualización integrada aplicada correctamente.' -ForegroundColor Green
Write-Host 'Reinicia DragonBase Studio.' -ForegroundColor Cyan
Write-Host 'Portal multiusuario: menú -> Portal multiusuario.' -ForegroundColor Cyan
Write-Host 'Pruebas: menú -> Operación -> Actividades y pruebas.' -ForegroundColor Cyan
Write-Host 'Después ejecuta PROBAR_PORTAL_Y_CENTRO.bat desde la carpeta extraída del ZIP.' -ForegroundColor Cyan
