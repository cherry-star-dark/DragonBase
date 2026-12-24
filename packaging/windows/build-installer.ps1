$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Push-Location $Root
try {
    $PyLauncher = Get-Command py.exe -ErrorAction SilentlyContinue
    if (-not $PyLauncher) { $PyLauncher = Get-Command py -ErrorAction SilentlyContinue }
    if (-not $PyLauncher) { throw 'No se encontró Python Install Manager (py.exe).' }

    $version = & $PyLauncher.Source -3.12 --version 2>&1
    if ($LASTEXITCODE -ne 0 -or ($version -notmatch 'Python 3\.12\.')) {
        throw 'El constructor del launcher requiere Python 3.12 x64. Esto es solo para compilar el EXE; DragonBase en el PC usa Python 3.15 y PostgreSQL 19.'
    }

    & $PyLauncher.Source -3.12 -m pip install --upgrade pyinstaller
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo instalar PyInstaller en el entorno de construcción Python 3.12.' }

    & $PyLauncher.Source -3.12 -m PyInstaller --noconfirm --clean --onefile --windowed `
        --name DragonBaseLauncher `
        --icon DragonBase_Dragon_Icon.ico `
        packaging/windows/launcher.py
    if ($LASTEXITCODE -ne 0) { throw 'Falló la compilación del launcher DragonBase.' }

    New-Item -ItemType Directory -Force packaging/windows/build | Out-Null
    Copy-Item dist/DragonBaseLauncher.exe packaging/windows/build/DragonBaseLauncher.exe -Force

    $isccCandidates = @(
        "$env:ProgramFiles\Inno Setup 7\ISCC.exe",
        "${env:ProgramFiles(x86)}\Inno Setup 7\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
    )
    $iscc = $isccCandidates | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
    if (-not $iscc) { throw 'No se encontró Inno Setup 6/7. Instálalo antes de compilar el instalador.' }

    & $iscc packaging/windows/DragonBase.iss
    if ($LASTEXITCODE -ne 0) { throw 'Falló la compilación del instalador Inno Setup.' }

    Write-Host 'Instalador Windows compilado:' -ForegroundColor Green
    Write-Host (Join-Path $Root 'packaging/windows/output/DragonBaseSetup-0.9.3.exe') -ForegroundColor Cyan
    Write-Host 'Nota: el instalador de DragonBase requiere PostgreSQL 19 y Python 3.15 x64 instalados en el PC.' -ForegroundColor Yellow
}
finally {
    Pop-Location
}
