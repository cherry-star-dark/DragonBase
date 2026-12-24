$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$DataRoot = Join-Path $env:LOCALAPPDATA 'DragonBase'
$EnvFile = Join-Path $DataRoot '.env'
$Python = Join-Path (Join-Path $env:LOCALAPPDATA 'DragonBase') '.venv\Scripts\python.exe'
$ReportDir = Join-Path $DataRoot 'reports'
$Report = Join-Path $ReportDir ('acceptance-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.log')

if (-not (Test-Path $EnvFile)) { throw "No existe la configuración local: $EnvFile. Ejecuta CONFIGURAR_DRAGONBASE.bat primero." }
if (-not (Test-Path $Python)) { throw 'No existe el entorno Python local. Ejecuta INICIAR_DRAGONBASE.bat al menos una vez para preparar Python y dependencias.' }
New-Item -ItemType Directory -Force -Path $ReportDir | Out-Null

# Load the protected local .env into this process only; never print secret values.
foreach ($line in Get-Content $EnvFile) {
    if ([string]::IsNullOrWhiteSpace($line) -or $line.TrimStart().StartsWith('#')) { continue }
    $separator = $line.IndexOf('=')
    if ($separator -le 0) { continue }
    $name = $line.Substring(0, $separator).Trim()
    $value = $line.Substring($separator + 1)
    [Environment]::SetEnvironmentVariable($name, $value, 'Process')
}

$required = @('DATABASE_URL','DRAGONBASE_PROVISIONER_URL','DRAGONBASE_ADMIN_KEY','DRAGONBASE_ROLE_SECRET','DRAGONBASE_JWT_SECRET','DRAGONBASE_API_KEY_PEPPER')
$missing = @($required | Where-Object { -not [Environment]::GetEnvironmentVariable($_, 'Process') })
if ($missing.Count -gt 0) { throw ('Faltan variables locales: ' + ($missing -join ', ') + '. Ejecuta CONFIGURAR_DRAGONBASE.bat.') }

$service = Get-Service -Name 'postgresql-x64-19' -ErrorAction SilentlyContinue
if (-not $service -or $service.Status -ne 'Running') { throw 'El servicio postgresql-x64-19 no está iniciado.' }
$pgReady = Join-Path $env:ProgramFiles 'PostgreSQL\19\bin\pg_isready.exe'
if (Test-Path $pgReady) {
    & $pgReady -q -h 127.0.0.1 -p 5432 -d dragonbase_control -U dragonbase_app
    if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL 19 no responde en 127.0.0.1:5432.' }
}

Write-Host 'DragonBase · Suite de aceptación funcional' -ForegroundColor Red
Write-Host 'La prueba crea un proyecto temporal, prueba Auth/RLS/Storage/Document DB/Realtime/migraciones y lo elimina al terminar.' -ForegroundColor Gray
Write-Host 'No imprime contraseñas ni llaves.' -ForegroundColor Gray

$testDeps = Start-Process -FilePath $Python -ArgumentList @('-m','pip','install','-r',('"' + (Join-Path $Root 'requirements-dev.txt') + '"'),'--disable-pip-version-check') -WorkingDirectory $Root -Wait -PassThru -NoNewWindow
if ($testDeps.ExitCode -ne 0) { throw "No se pudieron preparar dependencias de pruebas. Código: $($testDeps.ExitCode)" }

$pytest = Start-Process -FilePath $Python -ArgumentList @('-m','pytest','-q','--tb=short','tests/test_security.py','tests/test_project_config.py','tests/test_api_integration.py') -WorkingDirectory $Root -Wait -PassThru -NoNewWindow -RedirectStandardOutput $Report -RedirectStandardError ($Report + '.err')
if (Test-Path ($Report + '.err')) {
    $stderr = Get-Content ($Report + '.err') -Raw
    if ($stderr) { Add-Content -Path $Report -Value "`r`n--- STDERR ---`r`n$stderr" -Encoding UTF8 }
    Remove-Item ($Report + '.err') -Force
}
Get-Content $Report
if ($pytest.ExitCode -ne 0) { throw "La suite de aceptación falló (código $($pytest.ExitCode)). Informe: $Report" }
Write-Host ''
Write-Host 'ACEPTACIÓN FUNCIONAL: PASS' -ForegroundColor Green
Write-Host "Informe: $Report" -ForegroundColor Cyan
Write-Host 'Criterio: cero pruebas fallidas/errores y la prueba de integración PostgreSQL ejecutada (no skipped).' -ForegroundColor Gray
