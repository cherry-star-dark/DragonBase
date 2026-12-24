$ErrorActionPreference = 'Stop'
$DataRoot = Join-Path $env:LOCALAPPDATA 'DragonBase'
$EnvPath = Join-Path $DataRoot '.env'
if (-not (Test-Path $EnvPath)) { throw "No existe $EnvPath. Ejecuta primero CONFIGURAR_DRAGONBASE.bat." }
$values = [ordered]@{}
foreach ($line in Get-Content $EnvPath) {
    if ($line -match '^\s*#' -or $line -notmatch '^([^=]+)=(.*)$') { continue }
    $values[$Matches[1].Trim()] = $Matches[2]
}
function New-HexSecret([int]$Bytes=32) {
    $buffer=New-Object byte[] $Bytes; $rng=[Security.Cryptography.RandomNumberGenerator]::Create()
    try {$rng.GetBytes($buffer)} finally {$rng.Dispose()}
    return ([BitConverter]::ToString($buffer)).Replace('-','').ToLowerInvariant()
}
if (-not $values['DRAGONBASE_REPORT_MASTER_KEY']) { $values['DRAGONBASE_REPORT_MASTER_KEY'] = New-HexSecret 32 }
if (-not $values['DRAGONBASE_PUBLIC_URL']) { $values['DRAGONBASE_PUBLIC_URL'] = 'http://127.0.0.1:8765' }
if (-not $values.Contains('DRAGONBASE_SMTP_HOST')) { $values['DRAGONBASE_SMTP_HOST'] = '' }
if (-not $values.Contains('DRAGONBASE_SMTP_PORT')) { $values['DRAGONBASE_SMTP_PORT'] = '587' }
if (-not $values.Contains('DRAGONBASE_SMTP_USER')) { $values['DRAGONBASE_SMTP_USER'] = '' }
if (-not $values.Contains('DRAGONBASE_SMTP_PASSWORD')) { $values['DRAGONBASE_SMTP_PASSWORD'] = '' }
if (-not $values.Contains('DRAGONBASE_SMTP_FROM')) { $values['DRAGONBASE_SMTP_FROM'] = '' }
if (-not $values.Contains('DRAGONBASE_SMTP_SSL')) { $values['DRAGONBASE_SMTP_SSL'] = 'false' }
$lines = foreach ($key in $values.Keys) { "$key=$($values[$key])" }
Set-Content -Path $EnvPath -Value $lines -Encoding ASCII
try {
    $identity = if ($env:USERDOMAIN) { "$($env:USERDOMAIN)\$($env:USERNAME)" } else { $env:USERNAME }
    & icacls $EnvPath /inheritance:r /grant:r "$identity`:(F)" 'SYSTEM:(F)' | Out-Null
} catch { Write-Warning 'No se pudieron restringir los permisos ACL del .env.' }
Write-Host "Clave maestra segura preparada en $EnvPath" -ForegroundColor Green
Write-Host 'Configura SMTP en ese archivo antes de emitir documentos protegidos.' -ForegroundColor Yellow
Write-Host 'No compartas el .env. La clave maestra es necesaria para recuperar el vault cifrado.' -ForegroundColor Yellow
