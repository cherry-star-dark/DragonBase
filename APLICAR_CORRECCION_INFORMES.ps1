$ErrorActionPreference = 'Stop'
$PackageRoot = $PSScriptRoot
$DefaultRoot = 'C:\Users\Leona\Downloads\DragonBase_Native_PG19\DragonBase_Native_PG19'
$InputRoot = Read-Host "Carpeta principal de DragonBase (Enter para usar: $DefaultRoot)"
$ProjectRoot = if ([string]::IsNullOrWhiteSpace($InputRoot)) { $DefaultRoot } else { $InputRoot.Trim().Trim('"') }

$Required = @('app\main.py','app\extended.py','scripts\validate_project.py','tests\test_project_config.py','.gitignore','packaging\windows\DragonBase.wxs','packaging\windows\build-msi.ps1')
foreach ($relative in $Required) {
    if (-not (Test-Path -LiteralPath (Join-Path $ProjectRoot $relative) -PathType Leaf)) {
        throw "No encontré '$relative' en '$ProjectRoot'. No se modificó ningún archivo."
    }
}

$Files = @(
    'app\main.py',
    'app\extended.py',
    'scripts\validate_project.py',
    'tests\test_project_config.py',
    'tests\test_secure_report_context_contract.py',
    'scripts\run-secure-reports-fix-validation.ps1',
    'PROBAR_CORRECCION_REPORTES.bat',
    'docs\CORRECCION_INFORMES_SEGUROS.md',
    'LEEME_CORRECCION_INFORMES.txt'
)
foreach ($relative in $Files) {
    if (-not (Test-Path -LiteralPath (Join-Path $PackageRoot $relative) -PathType Leaf)) {
        throw "El ZIP está incompleto: falta '$relative'. No se modificó ningún archivo."
    }
}

$Stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$BackupRoot = Join-Path $ProjectRoot "backups\correccion_informes_$Stamp"
$Installed = New-Object System.Collections.Generic.List[string]
$BackedUp = @{}
try {
    foreach ($relative in $Files) {
        $source = Join-Path $PackageRoot $relative
        $destination = Join-Path $ProjectRoot $relative
        $destinationParent = Split-Path -Parent $destination
        New-Item -ItemType Directory -Force -Path $destinationParent | Out-Null
        if (Test-Path -LiteralPath $destination -PathType Leaf) {
            $backup = Join-Path $BackupRoot $relative
            New-Item -ItemType Directory -Force -Path (Split-Path -Parent $backup) | Out-Null
            Copy-Item -LiteralPath $destination -Destination $backup -Force
            $BackedUp[$destination] = $backup
        }
        $Installed.Add($destination)
        Copy-Item -LiteralPath $source -Destination $destination -Force
        Write-Host "Actualizado: $relative" -ForegroundColor Green
    }

    $Python = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
    if (Test-Path -LiteralPath $Python -PathType Leaf) {
        Push-Location $ProjectRoot
        try {
            & $Python -m py_compile app\main.py app\extended.py scripts\validate_project.py tests\test_project_config.py tests\test_secure_report_context_contract.py
            if ($LASTEXITCODE -ne 0) { throw 'La comprobación de sintaxis Python falló.' }
        }
        finally { Pop-Location }
    } else {
        Write-Host 'Aviso: no encontré .venv\Scripts\python.exe; omito la comprobación de sintaxis durante la instalación.' -ForegroundColor Yellow
    }
}
catch {
    Write-Host 'Ocurrió un error. Se restaurarán los archivos sustituidos.' -ForegroundColor Red
    for ($i = $Installed.Count - 1; $i -ge 0; $i--) {
        $destination = $Installed[$i]
        if ($BackedUp.ContainsKey($destination) -and (Test-Path -LiteralPath $BackedUp[$destination])) {
            Copy-Item -LiteralPath $BackedUp[$destination] -Destination $destination -Force
        } elseif (Test-Path -LiteralPath $destination) {
            Remove-Item -LiteralPath $destination -Force
        }
    }
    throw
}

$Report = @"
DragonBase - correccion de informes seguros
Fecha: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')
Carpeta: $ProjectRoot
Archivos actualizados: $($Files.Count)
Respaldos anteriores: $BackupRoot
Base de datos, migraciones, credenciales y archivos .env locales: sin cambios.
"@
Set-Content -LiteralPath (Join-Path $ProjectRoot 'CORRECCION_INFORMES_APLICADA.txt') -Value $Report -Encoding UTF8
Write-Host ''
Write-Host 'Correccion aplicada correctamente.' -ForegroundColor Green
Write-Host "Respaldos: $BackupRoot" -ForegroundColor Cyan
Write-Host 'Reinicia DragonBase antes de ejecutar las pruebas.' -ForegroundColor Cyan
