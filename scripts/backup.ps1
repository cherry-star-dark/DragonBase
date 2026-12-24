$ErrorActionPreference = 'Stop'
$PgBin = Join-Path $env:ProgramFiles 'PostgreSQL\19\bin'
$DumpAll = Join-Path $PgBin 'pg_dumpall.exe'
if (-not (Test-Path $DumpAll)) { throw "No se encontró pg_dumpall.exe en $PgBin." }
$service = Get-Service -Name 'postgresql-x64-19' -ErrorAction SilentlyContinue
if (-not $service -or $service.Status -ne 'Running') { throw 'PostgreSQL 19 no está iniciado.' }
$DataRoot = Join-Path $env:LOCALAPPDATA 'DragonBase'
$BackupRoot = Join-Path $DataRoot 'backups'
New-Item -ItemType Directory -Force -Path $BackupRoot | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
$file = Join-Path $BackupRoot "dragonbase_cluster_$stamp.sql"
$secure = Read-Host 'Contraseña del administrador PostgreSQL (postgres)' -AsSecureString
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
try { $env:PGPASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) }
finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr); $secure.Dispose() }
try {
    & $DumpAll -h 127.0.0.1 -p 5432 -U postgres --clean --if-exists -f $file
    if ($LASTEXITCODE -ne 0) { Remove-Item $file -Force -ErrorAction SilentlyContinue; throw 'pg_dumpall no pudo crear el respaldo. Comprueba la contraseña de postgres.' }
} finally {
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
}
Write-Host "Respaldo PostgreSQL creado: $file" -ForegroundColor Green
Write-Host 'Guarda una segunda copia en otro disco. Los respaldos no sustituyen una copia externa.' -ForegroundColor Yellow
Read-Host 'Pulsa Enter para cerrar'
