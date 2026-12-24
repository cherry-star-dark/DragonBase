$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Psql = Join-Path $env:ProgramFiles 'PostgreSQL\19\bin\psql.exe'
$Migration = Join-Path $Root 'database\migrations\005_multi_tenant_platform.sql'

if (-not (Test-Path -LiteralPath $Psql)) { throw "No se encontró psql.exe: $Psql" }
if (-not (Test-Path -LiteralPath $Migration)) { throw "No se encontró la migración: $Migration" }

function Invoke-PsqlProcess {
    param(
        [Parameter(Mandatory = $true)][string]$Arguments,
        [Parameter(Mandatory = $true)][string]$Password
    )

    $startInfo = New-Object System.Diagnostics.ProcessStartInfo
    $startInfo.FileName = $Psql
    $startInfo.Arguments = $Arguments
    $startInfo.WorkingDirectory = $Root
    $startInfo.UseShellExecute = $false
    $startInfo.CreateNoWindow = $true
    $startInfo.RedirectStandardOutput = $true
    $startInfo.RedirectStandardError = $true
    $startInfo.EnvironmentVariables['PGPASSWORD'] = $Password

    $process = New-Object System.Diagnostics.Process
    $process.StartInfo = $startInfo

    try {
        if (-not $process.Start()) {
            throw 'No se pudo iniciar psql.exe.'
        }

        # Leer ambas tuberías de forma asíncrona evita bloqueos y evita que
        # PowerShell convierta NOTICE normales de PostgreSQL en NativeCommandError.
        $stdoutTask = $process.StandardOutput.ReadToEndAsync()
        $stderrTask = $process.StandardError.ReadToEndAsync()
        $process.WaitForExit()
        $stdout = $stdoutTask.Result
        $stderr = $stderrTask.Result
        $exitCode = $process.ExitCode

        if ($stdout) { Write-Host $stdout.TrimEnd() }
        if ($stderr) {
            foreach ($line in ($stderr -split "`r?`n")) {
                if ($line.Trim()) { Write-Host $line -ForegroundColor DarkYellow }
            }
        }

        return $exitCode
    }
    finally {
        try { $startInfo.EnvironmentVariables.Remove('PGPASSWORD') | Out-Null } catch {}
        $process.Dispose()
    }
}

Write-Host ''
Write-Host 'DRAGONBASE - Migracion multiusuario' -ForegroundColor Cyan
Write-Host 'La migracion 005 es aditiva: no elimina ni reasigna proyectos existentes.' -ForegroundColor Gray
Write-Host 'La migracion deshabilita webhooks antiguos que no tengan clave de firma.' -ForegroundColor Yellow
Write-Host 'Se requiere un respaldo verificado antes de continuar.' -ForegroundColor Yellow
$confirm = Read-Host 'Escribe APLICAR para continuar'
if ($confirm -cne 'APLICAR') {
    Write-Host 'Cancelado sin cambios.' -ForegroundColor Yellow
    exit 0
}

$secure = Read-Host 'Contrasena del usuario PostgreSQL postgres' -AsSecureString
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
$plain = $null
try {
    $plain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr)
}
finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr)
    $secure.Dispose()
}

try {
    $escapedMigration = $Migration.Replace('"', '\"')
    $migrationArgs = '-X -h 127.0.0.1 -p 5432 -U postgres -d dragonbase_control -v ON_ERROR_STOP=1 -f "' + $escapedMigration + '"'

    Write-Host ''
    Write-Host 'Aplicando migracion 005...' -ForegroundColor Cyan
    $migrationExit = Invoke-PsqlProcess -Arguments $migrationArgs -Password $plain
    if ($migrationExit -ne 0) {
        throw "psql termino la migracion con codigo $migrationExit. No se declara aplicada."
    }

    $verifySql = @'
SELECT concat_ws('|',
    CASE WHEN to_regclass('control.platform_users') IS NOT NULL THEN 'OK' ELSE 'MISSING:platform_users' END,
    CASE WHEN to_regclass('control.platform_sessions') IS NOT NULL THEN 'OK' ELSE 'MISSING:platform_sessions' END,
    CASE WHEN to_regclass('control.organizations') IS NOT NULL THEN 'OK' ELSE 'MISSING:organizations' END,
    CASE WHEN to_regclass('control.organization_memberships') IS NOT NULL THEN 'OK' ELSE 'MISSING:organization_memberships' END,
    CASE WHEN to_regclass('control.organization_invites') IS NOT NULL THEN 'OK' ELSE 'MISSING:organization_invites' END,
    CASE WHEN to_regclass('control.platform_email_tokens') IS NOT NULL THEN 'OK' ELSE 'MISSING:platform_email_tokens' END,
    CASE WHEN to_regclass('control.rate_limit_buckets') IS NOT NULL THEN 'OK' ELSE 'MISSING:rate_limit_buckets' END,
    CASE WHEN to_regclass('control.webhook_deliveries') IS NOT NULL THEN 'OK' ELSE 'MISSING:webhook_deliveries' END,
    CASE WHEN to_regclass('control.scheduled_jobs') IS NOT NULL THEN 'OK' ELSE 'MISSING:scheduled_jobs' END,
    CASE WHEN to_regclass('control.scheduled_job_runs') IS NOT NULL THEN 'OK' ELSE 'MISSING:scheduled_job_runs' END,
    CASE WHEN EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='control' AND table_name='projects' AND column_name='organization_id') THEN 'OK' ELSE 'MISSING:projects.organization_id' END,
    CASE WHEN EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='control' AND table_name='webhooks' AND column_name='signing_secret_enc') THEN 'OK' ELSE 'MISSING:webhooks.signing_secret_enc' END
);
'@
    $escapedSql = $verifySql.Trim().Replace('"', '\"').Replace("`r", ' ').Replace("`n", ' ')
    $verifyArgs = '-X -A -t -h 127.0.0.1 -p 5432 -U postgres -d dragonbase_control -v ON_ERROR_STOP=1 -c "' + $escapedSql + '"'

    Write-Host ''
    Write-Host 'Verificando tablas y columnas creadas...' -ForegroundColor Cyan
    $verifyOutput = & {
        $script:capturedVerification = $null
        $startInfo = New-Object System.Diagnostics.ProcessStartInfo
        $startInfo.FileName = $Psql
        $startInfo.Arguments = $verifyArgs
        $startInfo.WorkingDirectory = $Root
        $startInfo.UseShellExecute = $false
        $startInfo.CreateNoWindow = $true
        $startInfo.RedirectStandardOutput = $true
        $startInfo.RedirectStandardError = $true
        $startInfo.EnvironmentVariables['PGPASSWORD'] = $plain
        $proc = New-Object System.Diagnostics.Process
        $proc.StartInfo = $startInfo
        try {
            if (-not $proc.Start()) { throw 'No se pudo iniciar psql para verificar.' }
            $outTask = $proc.StandardOutput.ReadToEndAsync()
            $errTask = $proc.StandardError.ReadToEndAsync()
            $proc.WaitForExit()
            $script:capturedVerification = [pscustomobject]@{
                ExitCode = $proc.ExitCode
                StdOut = $outTask.Result
                StdErr = $errTask.Result
            }
        }
        finally {
            try { $startInfo.EnvironmentVariables.Remove('PGPASSWORD') | Out-Null } catch {}
            $proc.Dispose()
        }
        $script:capturedVerification
    }

    if ($verifyOutput.StdOut) { Write-Host $verifyOutput.StdOut.Trim() }
    if ($verifyOutput.StdErr) {
        foreach ($line in ($verifyOutput.StdErr -split "`r?`n")) {
            if ($line.Trim()) { Write-Host $line -ForegroundColor DarkYellow }
        }
    }
    if ($verifyOutput.ExitCode -ne 0) {
        throw "La consulta de validacion fallo con codigo $($verifyOutput.ExitCode)."
    }

    $statuses = $verifyOutput.StdOut.Trim().Split('|')
    $missing = @($statuses | Where-Object { $_ -ne 'OK' })
    if ($statuses.Count -ne 12 -or $missing.Count -gt 0) {
        throw ('La migracion no paso la validacion. Elementos: ' + ($missing -join ', '))
    }

    Write-Host ''
    Write-Host 'MIGRACION 005 APLICADA Y VALIDADA CORRECTAMENTE.' -ForegroundColor Green
    Write-Host 'Las 12 comprobaciones de esquema pasaron.' -ForegroundColor Green
    Write-Host 'Ahora puedes reiniciar DragonBase para cargar /platform.' -ForegroundColor Green
}
finally {
    $plain = $null
}
