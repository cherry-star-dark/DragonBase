$root = Join-Path $env:LOCALAPPDATA 'DragonBase'
$files = @((Join-Path $root 'dragonbase-api.log'), (Join-Path $root 'dragonbase-api-error.log'))
foreach ($file in $files) {
    if (Test-Path $file) {
        Write-Host "`n===== $file =====" -ForegroundColor Red
        Get-Content $file -Tail 120
    } else {
        Write-Host "No existe todavía: $file" -ForegroundColor Yellow
    }
}
Read-Host 'Pulsa Enter para cerrar'
