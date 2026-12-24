$ErrorActionPreference = 'Stop'

function Convert-SecureStringToPlainText([Security.SecureString]$SecureValue) {
    $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($SecureValue)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
}
function New-SecretHex([int]$Bytes = 32) {
    $buffer = New-Object byte[] $Bytes
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($buffer) } finally { $rng.Dispose() }
    return ([BitConverter]::ToString($buffer)).Replace('-', '').ToLowerInvariant()
}

$pgBin = Join-Path $env:ProgramFiles 'PostgreSQL\19\bin'
$psql = Join-Path $pgBin 'psql.exe'
$service = Get-Service -Name 'postgresql-x64-19' -ErrorAction SilentlyContinue
if (-not $service) { throw 'No se encontró postgresql-x64-19. Comprueba la instalación nativa de PostgreSQL 19.' }
if ($service.Status -ne 'Running') { Start-Service 'postgresql-x64-19'; Start-Sleep -Seconds 3 }
if (-not (Test-Path $psql)) { throw "No se encontró psql.exe en $pgBin." }

Write-Host ''
Write-Host 'DRAGONBASE · Configuración PostgreSQL 19 nativo' -ForegroundColor Red
Write-Host 'Se comprobarán las dos cuentas antes de guardar la configuración.' -ForegroundColor Gray
Write-Host 'Las contraseñas no se muestran ni se escriben en el repositorio.' -ForegroundColor Gray
$appSecure = Read-Host 'Contraseña de dragonbase_app' -AsSecureString
$provSecure = Read-Host 'Contraseña de dragonbase_provisioner' -AsSecureString
$appPassword = Convert-SecureStringToPlainText $appSecure
$provPassword = Convert-SecureStringToPlainText $provSecure
$appSecure.Dispose(); $provSecure.Dispose()
if ([string]::IsNullOrWhiteSpace($appPassword) -or [string]::IsNullOrWhiteSpace($provPassword)) {
    $appPassword = $null; $provPassword = $null
    throw 'Las dos contraseñas son obligatorias.'
}

try {
    $env:PGPASSWORD = $appPassword
    # Normalize booleans to psql-style t/f. SQL boolean-to-text concatenation
    # otherwise returns "true"/"false", which the previous regex rejected.
    $appCheck = & $psql -X -A -t -v ON_ERROR_STOP=1 -h 127.0.0.1 -p 5432 -U dragonbase_app -d dragonbase_control -c "SELECT current_user || '|' || current_database() || '|' || current_setting('server_version_num') || '|' || CASE WHEN rolsuper THEN 't' ELSE 'f' END || '|' || CASE WHEN rolcreatedb THEN 't' ELSE 'f' END || '|' || CASE WHEN rolcreaterole THEN 't' ELSE 'f' END || '|' || CASE WHEN rolinherit THEN 't' ELSE 'f' END || '|' || CASE WHEN rolbypassrls THEN 't' ELSE 'f' END FROM pg_roles WHERE rolname=current_user;" 2>&1
    $appLine = (($appCheck -join '').Trim())
    if ($LASTEXITCODE -ne 0 -or $appLine -notmatch '^dragonbase_app\|dragonbase_control\|19[0-9]+\|f\|f\|f\|f\|f$') {
        throw "dragonbase_app debe conectar a PostgreSQL 19 y ser NO SUPERUSER, NOCREATEDB, NOCREATEROLE, NOINHERIT y NOBYPASSRLS. Revisa la salida: $appLine"
    }

    $env:PGPASSWORD = $provPassword
    $provCheck = & $psql -X -A -t -v ON_ERROR_STOP=1 -h 127.0.0.1 -p 5432 -U dragonbase_provisioner -d postgres -c "SELECT current_user || '|' || CASE WHEN rolsuper THEN 't' ELSE 'f' END || '|' || CASE WHEN rolcreatedb THEN 't' ELSE 'f' END || '|' || CASE WHEN rolcreaterole THEN 't' ELSE 'f' END || '|' || CASE WHEN rolinherit THEN 't' ELSE 'f' END || '|' || CASE WHEN rolbypassrls THEN 't' ELSE 'f' END || '|' || CASE WHEN rolreplication THEN 't' ELSE 'f' END FROM pg_roles WHERE rolname=current_user;" 2>&1
    $provLine = (($provCheck -join '').Trim())
    if ($LASTEXITCODE -ne 0 -or $provLine -notmatch '^dragonbase_provisioner\|f\|t\|t\|f\|f\|f$') {
        throw "dragonbase_provisioner debe ser LOGIN, CREATEDB y CREATEROLE, NOINHERIT, NOBYPASSRLS, NOREPLICATION y no SUPERUSER. Revisa la salida: $provLine"
    }

} finally {
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
}

$base = Join-Path $env:LOCALAPPDATA 'DragonBase'
$storage = Join-Path $base 'storage'
$existingSecrets = @{}
$existingEnv = Join-Path $base '.env'
if (Test-Path $existingEnv) {
    foreach ($existingLine in Get-Content $existingEnv) {
        if ($existingLine -match '^([^=]+)=(.*)$') { $existingSecrets[$Matches[1].Trim()] = $Matches[2] }
    }
}
$backups = Join-Path $base 'backups'
New-Item -ItemType Directory -Force -Path $base,$storage,$backups | Out-Null
$appEncoded = [Uri]::EscapeDataString($appPassword)
$provEncoded = [Uri]::EscapeDataString($provPassword)
$root = Split-Path -Parent $PSScriptRoot
$lines = @(
    "DATABASE_URL=postgresql://dragonbase_app:$appEncoded@127.0.0.1:5432/dragonbase_control",
    "DRAGONBASE_PROVISIONER_URL=postgresql://dragonbase_provisioner:$provEncoded@127.0.0.1:5432/postgres",
    'DRAGONBASE_CONTROL_SCHEMA=control',
    "DRAGONBASE_ADMIN_KEY=$(if ($existingSecrets['DRAGONBASE_ADMIN_KEY']) {$existingSecrets['DRAGONBASE_ADMIN_KEY']} else {New-SecretHex 32})",
    "DRAGONBASE_ROLE_SECRET=$(if ($existingSecrets['DRAGONBASE_ROLE_SECRET']) {$existingSecrets['DRAGONBASE_ROLE_SECRET']} else {New-SecretHex 32})",
    "DRAGONBASE_JWT_SECRET=$(if ($existingSecrets['DRAGONBASE_JWT_SECRET']) {$existingSecrets['DRAGONBASE_JWT_SECRET']} else {New-SecretHex 32})",
    "DRAGONBASE_API_KEY_PEPPER=$(if ($existingSecrets['DRAGONBASE_API_KEY_PEPPER']) {$existingSecrets['DRAGONBASE_API_KEY_PEPPER']} else {New-SecretHex 32})",
    "DRAGONBASE_REPORT_MASTER_KEY=$(if ($existingSecrets['DRAGONBASE_REPORT_MASTER_KEY']) {$existingSecrets['DRAGONBASE_REPORT_MASTER_KEY']} else {New-SecretHex 32})",
    "DRAGONBASE_PUBLIC_URL=$(if ($existingSecrets['DRAGONBASE_PUBLIC_URL']) {$existingSecrets['DRAGONBASE_PUBLIC_URL']} else {'http://127.0.0.1:8765'})",
    "DRAGONBASE_SMTP_HOST=$(if ($existingSecrets.ContainsKey('DRAGONBASE_SMTP_HOST')) {$existingSecrets['DRAGONBASE_SMTP_HOST']} else {''})",
    "DRAGONBASE_SMTP_PORT=$(if ($existingSecrets['DRAGONBASE_SMTP_PORT']) {$existingSecrets['DRAGONBASE_SMTP_PORT']} else {'587'})",
    "DRAGONBASE_SMTP_USER=$(if ($existingSecrets.ContainsKey('DRAGONBASE_SMTP_USER')) {$existingSecrets['DRAGONBASE_SMTP_USER']} else {''})",
    "DRAGONBASE_SMTP_PASSWORD=$(if ($existingSecrets.ContainsKey('DRAGONBASE_SMTP_PASSWORD')) {$existingSecrets['DRAGONBASE_SMTP_PASSWORD']} else {''})",
    "DRAGONBASE_SMTP_FROM=$(if ($existingSecrets.ContainsKey('DRAGONBASE_SMTP_FROM')) {$existingSecrets['DRAGONBASE_SMTP_FROM']} else {''})",
    "DRAGONBASE_SMTP_SSL=$(if ($existingSecrets['DRAGONBASE_SMTP_SSL']) {$existingSecrets['DRAGONBASE_SMTP_SSL']} else {'false'})",
    'DRAGONBASE_SQL_TIMEOUT_MS=15000',
    'DRAGONBASE_MAX_ROWS=500',
    'DRAGONBASE_MAX_UPLOAD_BYTES=26214400',
    'DRAGONBASE_CORS_ORIGINS=http://127.0.0.1:8765,http://localhost:8765',
    "DRAGONBASE_STORAGE_PATH=$($storage.Replace('\','/'))",
    "DRAGONBASE_BACKUP_PATH=$($backups.Replace('\','/'))",
    'FRONTEND_FILE=' + (Join-Path $root 'frontend\DragonBase.html').Replace('\','/')
)
$envPath = Join-Path $base '.env'
Set-Content -Path $envPath -Value $lines -Encoding ASCII
try {
    $identity = if ($env:USERDOMAIN) { "$($env:USERDOMAIN)\$($env:USERNAME)" } else { $env:USERNAME }
    & icacls $envPath /inheritance:r /grant:r "$identity`:(F)" 'SYSTEM:(F)' | Out-Null
} catch { Write-Warning 'No se pudieron restringir los permisos ACL. Protege manualmente la carpeta local.' }
$appPassword = $null; $provPassword = $null
Write-Host "Configuración verificada y guardada en: $envPath" -ForegroundColor Green
Write-Host 'PostgreSQL 19: conectado · dragonbase_app: validado · provisioner: validado.' -ForegroundColor Green
Write-Host 'No compartas el archivo .env ni lo subas a GitHub.' -ForegroundColor Yellow
