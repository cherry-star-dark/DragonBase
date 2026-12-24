$ErrorActionPreference = 'Stop'
$EnvPath = Join-Path $env:LOCALAPPDATA 'DragonBase\.env'
if (-not (Test-Path $EnvPath)) { throw 'No se encontró la configuración local. Ejecuta CONFIGURAR_DRAGONBASE.bat.' }
$line = Get-Content $EnvPath | Where-Object { $_ -match '^DRAGONBASE_ADMIN_KEY=' } | Select-Object -First 1
if (-not $line) { throw 'No se encontró DRAGONBASE_ADMIN_KEY.' }
$key = $line.Substring('DRAGONBASE_ADMIN_KEY='.Length)
$headers = @{ 'X-DragonBase-Key' = $key }
$base = 'http://127.0.0.1:8765'
$health = Invoke-RestMethod -Uri "$base/api/v1/ready" -TimeoutSec 10
$postgresMajor = 0
if ($null -ne $health.postgresql_major) {
    [void][int]::TryParse([string]$health.postgresql_major, [ref]$postgresMajor)
}
elseif ([string]$health.postgresql -match '^(?<major>\d+)') {
    $postgresMajor = [int]$Matches['major']
}
$statusReady = ([string]$health.status -eq 'ready' -or [string]$health.status -eq 'online')
$tenantReady = ($null -eq $health.PSObject.Properties['multi_tenant'] -or [bool]$health.multi_tenant)
if (-not ($statusReady -and $postgresMajor -ge 19 -and $tenantReady)) {
    throw "El motor no reporta PostgreSQL 19 listo para multiusuario: $($health | ConvertTo-Json -Compress)"
}
$project = $null
try {
    $name = 'DragonBase Smoke ' + (Get-Date -Format 'yyyyMMddHHmmss')
    $body = @{ name = $name } | ConvertTo-Json
    $project = Invoke-RestMethod -Method Post -Uri "$base/api/v1/projects" -Headers $headers -ContentType 'application/json' -Body $body -TimeoutSec 60
    $tableBody = @{ name = 'smoke_probe'; schema = 'public'; columns = @(@{ name='note'; type='text'; nullable=$false }) } | ConvertTo-Json -Depth 5
    Invoke-RestMethod -Method Post -Uri "$base/api/v1/projects/$($project.id)/tables" -Headers $headers -ContentType 'application/json' -Body $tableBody -TimeoutSec 30 | Out-Null
    $insertSql = @{ query = "INSERT INTO public.smoke_probe (note) VALUES ('dragonbase-smoke') RETURNING id;" } | ConvertTo-Json
    $inserted = Invoke-RestMethod -Method Post -Uri "$base/api/v1/projects/$($project.id)/sql/execute" -Headers $headers -ContentType 'application/json' -Body $insertSql -TimeoutSec 30
    if (-not $inserted.rows -or $inserted.rows.Count -lt 1) { throw 'El INSERT/RETURNING no devolvió un registro.' }
    $selectSql = @{ query = "SELECT COUNT(*) AS total FROM public.smoke_probe WHERE note='dragonbase-smoke';" } | ConvertTo-Json
    $selected = Invoke-RestMethod -Method Post -Uri "$base/api/v1/projects/$($project.id)/sql/execute" -Headers $headers -ContentType 'application/json' -Body $selectSql -TimeoutSec 30
    if ([int]$selected.rows[0].total -ne 1) { throw 'El SELECT no encontró el registro insertado.' }
    Write-Host 'DRAGONBASE NATIVE PG19 SMOKE TEST: PASS' -ForegroundColor Green
    Write-Host "PostgreSQL: $($health.postgresql)"
    Write-Host "Proyecto temporal: $($project.name)"
    Write-Host "Base del proyecto: $($project.database_name)"
    Write-Host 'Crear proyecto + crear tabla + INSERT + SELECT: PASS'
}
finally {
    if ($project) {
        try {
            Invoke-RestMethod -Method Delete -Uri "$base/api/v1/projects/$($project.id)?confirm=$([Uri]::EscapeDataString($project.name))" -Headers $headers -TimeoutSec 60 | Out-Null
            Write-Host 'Proyecto y base temporal eliminados después de la prueba.' -ForegroundColor Gray
        } catch {
            Write-Warning "No se pudo limpiar el proyecto temporal $($project.database_name). No lo elimines manualmente sin revisar el error: $($_.Exception.Message)"
        }
    }
}
Read-Host 'Pulsa Enter para cerrar'
