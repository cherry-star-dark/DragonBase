$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$ReportDir = Join-Path (Join-Path $env:LOCALAPPDATA 'DragonBase') 'reportes_pruebas'
$Report = Join-Path $ReportDir ('correccion-informes-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.log')
New-Item -ItemType Directory -Force -Path $ReportDir | Out-Null

$Python = Join-Path (Join-Path $env:LOCALAPPDATA 'DragonBase') '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $Python)) {
    $PythonCommand = Get-Command python -ErrorAction SilentlyContinue
    if (-not $PythonCommand) { throw 'No se encontró Python. No se ejecutaron las pruebas.' }
    $Python = $PythonCommand.Source
}

# Load the supported private local configuration without displaying or logging values.
$LocalAppData = [Environment]::GetFolderPath('LocalApplicationData')
$EnvFile = Join-Path $LocalAppData 'DragonBase\.env'
if (Test-Path -LiteralPath $EnvFile) {
    foreach ($line in Get-Content -LiteralPath $EnvFile) {
        if ([string]::IsNullOrWhiteSpace($line) -or $line.TrimStart().StartsWith('#')) { continue }
        $separator = $line.IndexOf('=')
        if ($separator -le 0) { continue }
        $name = $line.Substring(0, $separator).Trim()
        $value = $line.Substring($separator + 1).Trim()
        if ($name -match '^[A-Za-z_][A-Za-z0-9_]*$' -and -not [Environment]::GetEnvironmentVariable($name, 'Process')) {
            [Environment]::SetEnvironmentVariable($name, $value, 'Process')
        }
    }
}

function Invoke-Check([string]$Title, [string[]]$Arguments) {
    $header = "`r`n===== $Title ====="
    Write-Host $header -ForegroundColor Cyan
    Add-Content -LiteralPath $Report -Value $header -Encoding UTF8
    Push-Location $Root
    try {
        & $Python @Arguments 2>&1 | Tee-Object -FilePath $Report -Append
        $code = $LASTEXITCODE
    }
    finally { Pop-Location }
    Add-Content -LiteralPath $Report -Value "EXIT_CODE=$code" -Encoding UTF8
    if ($code -ne 0) { throw "$Title falló con código $code. Registro: $Report" }
}

"DragonBase - correccion de informes seguros`r`nFecha: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')`r`nRaiz: $Root`r`nPython: $Python`r`n" | Set-Content -LiteralPath $Report -Encoding UTF8
Write-Host 'La suite completa puede ejecutar pruebas PostgreSQL si las variables de integración están configuradas. SKIPPED no significa aprobado.' -ForegroundColor Yellow
Invoke-Check 'Suite completa de pruebas' @('-m','pytest','-q','tests','--tb=short')
Invoke-Check 'Validador estructural' @('scripts/validate_project.py')
Invoke-Check 'Compilación de módulos Python modificados' @('-m','py_compile','app/main.py','app/extended.py','scripts/validate_project.py')

$Node = Get-Command node -ErrorAction SilentlyContinue
if ($Node) {
    $section = "`r`n===== Sintaxis JavaScript ====="
    Add-Content -LiteralPath $Report -Value $section -Encoding UTF8
    foreach ($relative in @('frontend\dragonbase-bridge.js','frontend\dragonbase-modules.js')) {
        & $Node.Source --check (Join-Path $Root $relative) 2>&1 | Tee-Object -FilePath $Report -Append
        if ($LASTEXITCODE -ne 0) { throw "Falló la sintaxis de $relative. Registro: $Report" }
    }
    Add-Content -LiteralPath $Report -Value 'JavaScript: PASS' -Encoding UTF8
} else {
    Add-Content -LiteralPath $Report -Value 'JavaScript: SKIPPED (Node.js no disponible)' -Encoding UTF8
    Write-Host 'Node.js no está disponible; se omite la comprobación JavaScript.' -ForegroundColor Yellow
}

Add-Content -LiteralPath $Report -Value "`r`nFin: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" -Encoding UTF8
Write-Host "Validación terminada. Registro: $Report" -ForegroundColor Green
Write-Host 'Revisa los resultados PASS, FAILED y SKIPPED. Las pruebas omitidas no se cuentan como aprobadas.' -ForegroundColor Yellow
