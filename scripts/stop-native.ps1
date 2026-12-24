$DataRoot = Join-Path $env:LOCALAPPDATA 'DragonBase'
$PidPath = Join-Path $DataRoot 'dragonbase-api.pid'
if (Test-Path $PidPath) {
    $pidValue = 0
    [int]::TryParse((Get-Content $PidPath -Raw), [ref]$pidValue) | Out-Null
    if ($pidValue -gt 0) {
        $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$pidValue" -ErrorAction SilentlyContinue
        if ($proc -and $proc.CommandLine -match 'uvicorn app\.main:app') {
            Stop-Process -Id $pidValue -Force -ErrorAction SilentlyContinue
            Write-Host 'DragonBase API detenida. PostgreSQL y los datos permanecen intactos.' -ForegroundColor Green
        }
    }
    Remove-Item $PidPath -Force -ErrorAction SilentlyContinue
} else {
    Write-Host 'No se encontró un proceso registrado de DragonBase API.' -ForegroundColor Yellow
}
