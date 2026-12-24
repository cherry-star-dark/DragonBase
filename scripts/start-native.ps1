$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$DataRoot = Join-Path $env:LOCALAPPDATA 'DragonBase'
$EnvPath = Join-Path $DataRoot '.env'
$LogPath = Join-Path $DataRoot 'dragonbase-api.log'
$ErrorLogPath = Join-Path $DataRoot 'dragonbase-api-error.log'
$PidPath = Join-Path $DataRoot 'dragonbase-api.pid'
$InstallLogPath = Join-Path $DataRoot 'python-dependencies-install.log'

New-Item -ItemType Directory -Force -Path $DataRoot | Out-Null

# Run native processes through .NET Process instead of PowerShell's '&'.
# Windows PowerShell 5.1 can turn native stderr into a terminating
# NativeCommandError when ErrorActionPreference is Stop, even with 2>&1.
function ConvertTo-NativeArgument([string]$Argument) {
    if ($null -eq $Argument) { return '""' }
    if ($Argument -notmatch '[\s"]') { return $Argument }
    $escaped = $Argument -replace '(\\*)"', '$1$1\"'
    $escaped = $escaped -replace '(\\+)$', '$1$1'
    return '"' + $escaped + '"'
}

function Invoke-NativeProcess {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [Parameter(Mandatory = $true)][string[]]$Arguments,
        [string]$WorkingDirectory = $Root
    )

    if (-not (Test-Path $FilePath)) {
        throw "No se encontró el ejecutable: $FilePath"
    }

    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $FilePath
    $quotedArguments = @($Arguments | ForEach-Object { ConvertTo-NativeArgument ([string]$_) })
    $psi.Arguments = [string]::Join(' ', [string[]]$quotedArguments)
    $psi.WorkingDirectory = $WorkingDirectory
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true

    $process = New-Object System.Diagnostics.Process
    $process.StartInfo = $psi
    try {
        if (-not $process.Start()) {
            throw "No se pudo iniciar el proceso: $FilePath"
        }
        # Read both streams asynchronously to avoid pipe-buffer deadlocks.
        $stdoutTask = $process.StandardOutput.ReadToEndAsync()
        $stderrTask = $process.StandardError.ReadToEndAsync()
        $process.WaitForExit()
        $stdout = $stdoutTask.Result
        $stderr = $stderrTask.Result
        return [pscustomobject]@{
            ExitCode = [int]$process.ExitCode
            StdOut = [string]$stdout
            StdErr = [string]$stderr
        }
    }
    finally {
        $process.Dispose()
    }
}

function Write-NativeOutput($Result, [string]$LogFile = $null) {
    if ($Result.StdOut) {
        Write-Host $Result.StdOut.TrimEnd()
        if ($LogFile) { Add-Content -Path $LogFile -Value $Result.StdOut.TrimEnd() -Encoding UTF8 }
    }
    if ($Result.StdErr) {
        Write-Host $Result.StdErr.TrimEnd() -ForegroundColor DarkYellow
        if ($LogFile) { Add-Content -Path $LogFile -Value $Result.StdErr.TrimEnd() -Encoding UTF8 }
    }
}

if (-not (Test-Path $EnvPath)) {
    Write-Host 'No existe la configuración local. Ejecutando configurador...' -ForegroundColor Yellow
    & (Join-Path $PSScriptRoot 'configure-native.ps1')
}
if (-not (Test-Path $EnvPath)) { throw 'No se pudo crear %LOCALAPPDATA%\DragonBase\.env.' }
foreach ($line in Get-Content $EnvPath) {
    if ($line -match '^\s*#' -or $line -notmatch '^([^=]+)=(.*)$') { continue }
    [Environment]::SetEnvironmentVariable($Matches[1].Trim(), $Matches[2], 'Process')
}

# The installer can move the application away from an old source folder.
# Keep FRONTEND_FILE aligned with the actual installed Studio, not a stale path in .env.
$FrontendPath = Join-Path $Root 'frontend\DragonBase.html'
if (-not (Test-Path -LiteralPath $FrontendPath -PathType Leaf)) {
    throw "No se encontró la interfaz HTML instalada: $FrontendPath"
}
$FrontendValue = $FrontendPath.Replace('\', '/')
$EnvLines = @(Get-Content -LiteralPath $EnvPath)
$FrontendLineFound = $false
for ($i = 0; $i -lt $EnvLines.Count; $i++) {
    if ($EnvLines[$i] -match '^\s*FRONTEND_FILE\s*=') {
        $EnvLines[$i] = "FRONTEND_FILE=$FrontendValue"
        $FrontendLineFound = $true
    }
}
if (-not $FrontendLineFound) { $EnvLines += "FRONTEND_FILE=$FrontendValue" }
Set-Content -LiteralPath $EnvPath -Value $EnvLines -Encoding ASCII
[Environment]::SetEnvironmentVariable('FRONTEND_FILE', $FrontendValue, 'Process')

$service = Get-Service -Name 'postgresql-x64-19' -ErrorAction SilentlyContinue
if (-not $service) { throw 'No se encontró el servicio postgresql-x64-19. Instala PostgreSQL 19 x64.' }
if ($service.Status -ne 'Running') {
    Write-Host 'Iniciando servicio PostgreSQL 19...' -ForegroundColor Yellow
    Start-Service -Name 'postgresql-x64-19'
    Start-Sleep -Seconds 3
}
$pgReady = Join-Path $env:ProgramFiles 'PostgreSQL\19\bin\pg_isready.exe'
if (Test-Path $pgReady) {
    $readyResult = Invoke-NativeProcess -FilePath $pgReady -Arguments @('-q', '-h', '127.0.0.1', '-p', '5432', '-d', 'dragonbase_control', '-U', 'dragonbase_app')
    if ($readyResult.ExitCode -ne 0) { throw 'PostgreSQL 19 no acepta conexiones en 127.0.0.1:5432.' }
}

# Use the Python Install Manager explicitly; do not trust the WindowsApps alias.
$PyLauncher = Get-Command py.exe -ErrorAction SilentlyContinue
if (-not $PyLauncher) { $PyLauncher = Get-Command py -ErrorAction SilentlyContinue }
if (-not $PyLauncher) { throw 'No se encontró py.exe. Instala Python 3.15 x64 con Python Install Manager.' }
$PyPath = $PyLauncher.Source
$PythonVersion = Invoke-NativeProcess -FilePath $PyPath -Arguments @('-3.15', '--version')
if ($PythonVersion.ExitCode -ne 0 -or (($PythonVersion.StdOut + $PythonVersion.StdErr).Trim() -notmatch '^Python 3\.15\.')) {
    Write-NativeOutput $PythonVersion
    throw "No se pudo iniciar Python 3.15 mediante 'py -3.15'."
}
Write-Host "Runtime Python detectado: $(($PythonVersion.StdOut + $PythonVersion.StdErr).Trim())" -ForegroundColor Green

$VenvDir = Join-Path $DataRoot '.venv'
$VenvDir = [System.IO.Path]::GetFullPath($VenvDir)
$VenvPython = Join-Path $VenvDir 'Scripts\python.exe'
if (Test-Path $VenvDir) {
    $ReuseVenv = $false
    if (Test-Path $VenvPython) {
        $ExistingVersion = Invoke-NativeProcess -FilePath $VenvPython -Arguments @('--version')
        $ReuseVenv = ($ExistingVersion.ExitCode -eq 0 -and (($ExistingVersion.StdOut + $ExistingVersion.StdErr).Trim() -match '^Python 3\.15\.'))
    }
    if (-not $ReuseVenv) {
        $BackupName = '.venv-old-' + (Get-Date -Format 'yyyyMMdd-HHmmss')
        Write-Host "El entorno anterior no es Python 3.15. Se conservará como $BackupName" -ForegroundColor Yellow
        Rename-Item -Path $VenvDir -NewName $BackupName
    }
}

if (-not (Test-Path $VenvPython)) {
    Write-Host "Creando entorno Python 3.15 en $VenvDir ..." -ForegroundColor Cyan
    $venvResult = Invoke-NativeProcess -FilePath $PyPath -Arguments @('-3.15', '-m', 'venv', $VenvDir)
    Write-NativeOutput $venvResult
    if ($venvResult.ExitCode -ne 0 -or -not (Test-Path $VenvPython)) {
        throw 'No se pudo crear el entorno virtual con Python 3.15. Comprueba que el runtime incluya venv.'
    }
}

# Check imports without allowing PowerShell 5.1 to reinterpret native stderr.
# The full traceback is kept in a diagnostic log; a first-run missing import
# is expected and triggers pip installation below.
$importResult = Invoke-NativeProcess -FilePath $VenvPython -Arguments @('-c', 'import fastapi, psycopg, uvicorn, reportlab, pypdf')
if ($importResult.ExitCode -ne 0) {
    Set-Content -Path $InstallLogPath -Value 'Comprobación inicial de imports:' -Encoding UTF8
    if ($importResult.StdOut) { Add-Content -Path $InstallLogPath -Value $importResult.StdOut -Encoding UTF8 }
    if ($importResult.StdErr) { Add-Content -Path $InstallLogPath -Value $importResult.StdErr -Encoding UTF8 }

    Write-Host 'Faltan dependencias o falló una importación. Instalando requirements.txt...' -ForegroundColor Cyan
    Write-Host 'La primera instalación requiere conexión a Internet.' -ForegroundColor Gray
    $requirementsFile = Join-Path $Root 'requirements.txt'
    if (-not (Test-Path $requirementsFile)) { throw "No se encontró requirements.txt en $Root." }

    $pipResult = Invoke-NativeProcess -FilePath $VenvPython -Arguments @('-m', 'pip', 'install', '-r', $requirementsFile, '--disable-pip-version-check')
    Write-NativeOutput $pipResult $InstallLogPath
    if ($pipResult.ExitCode -ne 0) {
        throw "No se pudieron instalar las dependencias. Código pip: $($pipResult.ExitCode). Consulta $InstallLogPath"
    }

    $verifyResult = Invoke-NativeProcess -FilePath $VenvPython -Arguments @('-c', 'import fastapi, psycopg, uvicorn, reportlab, pypdf; print("Dependencias API y PDF: OK")')
    Write-NativeOutput $verifyResult $InstallLogPath
    if ($verifyResult.ExitCode -ne 0) {
        throw "Las dependencias se instalaron, pero falló la comprobación. Consulta $InstallLogPath"
    }
}
else {
    Write-Host 'Dependencias principales: OK' -ForegroundColor Green
}

if (Test-Path $PidPath) {
    $oldPid = 0
    [int]::TryParse((Get-Content $PidPath -Raw), [ref]$oldPid) | Out-Null
    $oldProcess = if ($oldPid -gt 0) { Get-CimInstance Win32_Process -Filter "ProcessId=$oldPid" -ErrorAction SilentlyContinue } else { $null }
    if ($oldProcess -and $oldProcess.CommandLine -match 'uvicorn app\.main:app') {
        Write-Host 'DragonBase API ya está en ejecución.' -ForegroundColor Green
        Start-Process 'http://127.0.0.1:8765'
        exit 0
    }
    Remove-Item $PidPath -Force -ErrorAction SilentlyContinue
}

Remove-Item $LogPath, $ErrorLogPath -Force -ErrorAction SilentlyContinue
$proc = Start-Process -FilePath $VenvPython `
    -ArgumentList @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8765') `
    -WorkingDirectory $Root -WindowStyle Hidden -PassThru `
    -RedirectStandardOutput $LogPath -RedirectStandardError $ErrorLogPath
Set-Content -Path $PidPath -Value $proc.Id -Encoding ASCII

$ready = $false
for ($i = 0; $i -lt 60; $i++) {
    Start-Sleep -Seconds 1
    try {
        $health = Invoke-RestMethod -Uri 'http://127.0.0.1:8765/api/v1/ready' -TimeoutSec 2

        # Current /ready contract returns: status=ready, postgresql_major=19,
        # multi_tenant=true. Keep backward compatibility with the legacy
        # health payload: status=online, postgresql='19.x'.
        $postgresMajor = 0
        if ($null -ne $health.postgresql_major) {
            [void][int]::TryParse([string]$health.postgresql_major, [ref]$postgresMajor)
        }
        elseif ([string]$health.postgresql -match '^(?<major>\d+)') {
            $postgresMajor = [int]$Matches['major']
        }
        $statusReady = ([string]$health.status -eq 'ready' -or [string]$health.status -eq 'online')
        $tenantReady = ($null -eq $health.PSObject.Properties['multi_tenant'] -or [bool]$health.multi_tenant)
        if ($statusReady -and $postgresMajor -ge 19 -and $tenantReady) {
            $ready = $true
            break
        }
    }
    catch {
        if ($proc.HasExited) { break }
    }
}
if (-not $ready) {
    $out = if (Test-Path $LogPath) { Get-Content $LogPath -Raw } else { 'Sin salida estándar.' }
    $err = if (Test-Path $ErrorLogPath) { Get-Content $ErrorLogPath -Raw } else { 'Sin errores registrados.' }
    throw "DragonBase API no inició contra PostgreSQL 19. Revisa:`n$LogPath`n$ErrorLogPath`n`n$err`n$out"
}
$postgresDisplay = if ($health.postgresql) { $health.postgresql } else { $health.postgresql_major }
Write-Host "DragonBase Engine en línea · PostgreSQL $postgresDisplay" -ForegroundColor Green
Write-Host 'Studio: http://127.0.0.1:8765' -ForegroundColor Cyan
Start-Process 'http://127.0.0.1:8765'
