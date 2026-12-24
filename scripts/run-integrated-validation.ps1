$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$ReportDir = Join-Path (Join-Path $env:LOCALAPPDATA 'DragonBase') 'reportes_pruebas'
$Report = Join-Path $ReportDir ('portal-y-centro-pruebas-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.log')
New-Item -ItemType Directory -Force -Path $ReportDir | Out-Null

$Python = Join-Path (Join-Path $env:LOCALAPPDATA 'DragonBase') '.venv\Scripts\python.exe'
if (-not (Test-Path $Python)) {
    $PythonCommand = Get-Command python -ErrorAction SilentlyContinue
    if (-not $PythonCommand) { throw 'No se encontró Python. Inicia DragonBase al menos una vez o instala Python.' }
    $Python = $PythonCommand.Source
}

# Load local runtime settings into this process only. Values are never written to the report.
$EnvFile = Join-Path $env:LOCALAPPDATA 'DragonBase\.env'
if (Test-Path $EnvFile) {
    foreach ($line in Get-Content $EnvFile) {
        if ([string]::IsNullOrWhiteSpace($line) -or $line.TrimStart().StartsWith('#')) { continue }
        $separator = $line.IndexOf('=')
        if ($separator -le 0) { continue }
        $name = $line.Substring(0, $separator).Trim()
        $value = $line.Substring($separator + 1)
        [Environment]::SetEnvironmentVariable($name, $value, 'Process')
    }
}

function Write-Section([string]$Title) {
    $line = "`r`n===== $Title ====="
    Write-Host $line -ForegroundColor Cyan
    Add-Content -Path $Report -Value $line -Encoding UTF8
}
function Invoke-PythonCheck([string]$Title, [string[]]$Arguments) {
    Write-Section $Title
    & $Python @Arguments 2>&1 | Tee-Object -FilePath $Report -Append
    $code = $LASTEXITCODE
    Add-Content -Path $Report -Value "EXIT_CODE=$code" -Encoding UTF8
    if ($code -ne 0) { throw "$Title falló con código $code. Revisa: $Report" }
}

"DragonBase - validación integrada Portal multiusuario + Centro de actividades y pruebas`r`nFecha: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')`r`nRaíz: $Root`r`n" | Set-Content -Path $Report -Encoding UTF8
Write-Host 'Se ejecutará la suite completa. Las pruebas que necesiten PostgreSQL pueden omitirse si falta la configuración.' -ForegroundColor Yellow

Invoke-PythonCheck 'Suite completa de pytest (incluye la prueba de aislamiento multiusuario)' @('-m','pytest','-q','tests','--tb=short')
Invoke-PythonCheck 'Validación estructural del proyecto' @('scripts/validate_project.py')

$Node = Get-Command node -ErrorAction SilentlyContinue
if ($Node) {
    Write-Section 'Sintaxis JavaScript del frontend'
    & $Node.Source --check (Join-Path $Root 'frontend\dragonbase-bridge.js') 2>&1 | Tee-Object -FilePath $Report -Append
    if ($LASTEXITCODE -ne 0) { throw "Error de sintaxis en dragonbase-bridge.js. Revisa: $Report" }
    & $Node.Source --check (Join-Path $Root 'frontend\dragonbase-modules.js') 2>&1 | Tee-Object -FilePath $Report -Append
    if ($LASTEXITCODE -ne 0) { throw "Error de sintaxis en dragonbase-modules.js. Revisa: $Report" }
    Add-Content -Path $Report -Value 'JavaScript: PASS' -Encoding UTF8
} else {
    Write-Section 'Sintaxis JavaScript del frontend'
    Write-Host 'OMITIDA: Node.js no está instalado o no está en PATH.' -ForegroundColor Yellow
    Add-Content -Path $Report -Value 'JavaScript: SKIPPED (Node.js no disponible)' -Encoding UTF8
}

$BrowserFailed = $false
# Browser mock is recorded independently: a failure is visible and makes the
# final process return non-zero without erasing API/unit or structural results.
Write-Section 'Prueba de navegador frontend_mock_test.py'
& $Python -c 'import playwright' 2>$null
if ($LASTEXITCODE -eq 0 -and (Test-Path (Join-Path $Root 'scripts\frontend_mock_test.py'))) {
    & $Python (Join-Path $Root 'scripts\frontend_mock_test.py') 2>&1 | Tee-Object -FilePath $Report -Append
    $browserCode = $LASTEXITCODE
    if ($browserCode -eq 0) {
        Add-Content -Path $Report -Value 'Frontend mock: PASS' -Encoding UTF8
    } else {
        Add-Content -Path $Report -Value "Frontend mock: FAILED (exit $browserCode); revisar el error anterior" -Encoding UTF8
        $BrowserFailed = $true
        Write-Host 'La prueba de navegador falló. El resultado queda registrado; revisa el error en el log.' -ForegroundColor Red
    }
} else {
    Add-Content -Path $Report -Value 'Frontend mock: SKIPPED (Playwright o script no disponible)' -Encoding UTF8
    Write-Host 'Prueba de navegador omitida: Playwright o el script no está disponible.' -ForegroundColor Yellow
}

Write-Section 'Fin de la ejecución'
Write-Host "Pruebas terminadas. Registro: $Report" -ForegroundColor Green
Write-Host 'Revisa los estados PASSED, FAILED y SKIPPED. SKIPPED no significa aprobado.' -ForegroundColor Yellow
if ($BrowserFailed) { exit 2 }
