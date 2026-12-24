$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Push-Location $Root
try {
    $py = Get-Command py.exe -ErrorAction SilentlyContinue
    if (-not $py) { $py = Get-Command py -ErrorAction SilentlyContinue }
    if (-not $py) { throw 'No se encontró Python Install Manager (py.exe).' }

    $pythonVersion = & $py.Source -3.12 --version 2>&1
    if ($LASTEXITCODE -ne 0 -or $pythonVersion -notmatch 'Python 3\.12\.') {
        throw 'La compilación del launcher requiere Python 3.12 x64. El runtime instalado de DragonBase utiliza Python 3.15 x64.'
    }

    & $py.Source -3.12 -m pip install --upgrade pyinstaller
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo instalar PyInstaller.' }
    & $py.Source -3.12 -m PyInstaller --noconfirm --clean --onefile --windowed `
        --name DragonBaseLauncher --icon DragonBase_Dragon_Icon.ico `
        packaging/windows/launcher.py
    if ($LASTEXITCODE -ne 0) { throw 'Falló la compilación de DragonBaseLauncher.' }

    $dotnet = Get-Command dotnet.exe -ErrorAction SilentlyContinue
    if (-not $dotnet) { $dotnet = Get-Command dotnet -ErrorAction SilentlyContinue }
    if (-not $dotnet) { throw 'Se requiere .NET SDK para compilar el instalador MSI con WiX 7.' }

    $wix = Get-Command wix.exe -ErrorAction SilentlyContinue
    if (-not $wix) { $wix = Get-Command wix -ErrorAction SilentlyContinue }
    if (-not $wix) {
        & $dotnet.Source tool install --global wix --version 7.0.1
        if ($LASTEXITCODE -ne 0) { throw 'No se pudo instalar WiX Toolset 7.0.1.' }
        $dotnetTools = Join-Path $env:USERPROFILE '.dotnet\tools'
        $env:PATH = "$dotnetTools;$env:PATH"
        $wix = Get-Command wix.exe -ErrorAction SilentlyContinue
        if (-not $wix) { $wix = Get-Command wix -ErrorAction SilentlyContinue }
    }
    if (-not $wix) { throw 'No se encontró wix.exe después de instalar la herramienta .NET.' }

    & $wix.Source extension add -g WixToolset.UI.wixext
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo preparar la extensión WixToolset.UI.wixext.' }

    $buildRoot = Join-Path $Root 'packaging\windows\build-msi'
    $stage = Join-Path $buildRoot 'stage'
    $outDir = Join-Path $Root 'packaging\windows\output'
    foreach ($dir in @($stage,$outDir)) {
        if (Test-Path $dir) { Remove-Item $dir -Recurse -Force }
        New-Item -ItemType Directory -Force $dir | Out-Null
    }

    Copy-Item (Join-Path $Root 'dist\DragonBaseLauncher.exe') $stage
    foreach ($dirName in @('app','frontend','branding','database','docs','sdk','scripts','tests')) {
        Copy-Item (Join-Path $Root $dirName) (Join-Path $stage $dirName) -Recurse
    }
    foreach ($file in @(
        'README.md','requirements.txt','requirements-dev.txt','.env.example','RELEASE_NOTES_0.10.0.md','INSTRUCCIONES.txt',
        'DragonBase_Dragon_Icon.ico','DragonBase_Dragon_Icon.png','DragonBase_Dragon_Icon.svg'
    )) {
        Copy-Item (Join-Path $Root $file) $stage
    }
    $runtimeFiles = @(
        'ABRIR_API_DOCS.bat', 'CONFIGURAR_DRAGONBASE.bat', 'CONFIGURAR_INFORMES_SEGUROS.bat',
        'INICIAR_DRAGONBASE.bat', 'PARAR_DRAGONBASE.bat', 'PRUEBA_ENGINE.bat',
        'PRUEBA_PLATAFORMA.bat', 'RESPALDAR_DRAGONBASE.bat', 'VER_CLAVE.bat',
        'VER_LOGS.bat', 'MIGRAR_DRAGONBASE_MULTIUSUARIO.bat'
    )
    foreach ($file in $runtimeFiles) {
        $source = Join-Path $Root $file
        if (Test-Path $source) { Copy-Item $source $stage }
    }

    # Package the full application source without machine-specific credentials or build debris.
    Get-ChildItem $stage -Recurse -Force |
        Where-Object { $_.Name -in @('__pycache__','.pytest_cache','.venv') -or $_.Extension -in @('.pyc','.pyo','.bak','.log') } |
        Sort-Object FullName -Descending |
        Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
    Get-ChildItem $stage -Recurse -File -Filter '.env*' |
        Where-Object { $_.Name -ne '.env.example' } |
        Remove-Item -Force

    $msi = Join-Path $outDir 'DragonBaseSetup-0.10.0-x64.msi'
    $wxs = Join-Path $Root 'packaging\windows\DragonBase.wxs'
    & $wix.Source build $wxs -arch x64 -ext WixToolset.UI.wixext -culture es-ES `
        -d "SourceDir=$stage" -nohardlinks -o $msi
    if ($LASTEXITCODE -ne 0) { throw 'WiX 7 no pudo generar el instalador MSI.' }
    if (-not (Test-Path $msi)) { throw 'WiX no generó el MSI esperado.' }

    Write-Host 'Instalador MSI de DragonBase compilado:' -ForegroundColor Green
    Write-Host $msi -ForegroundColor Cyan
    Write-Host 'Instala la aplicación; PostgreSQL 19 x64 y Python 3.15 x64 deben estar instalados previamente.' -ForegroundColor Yellow
    Write-Host 'Los datos y secretos permanecen fuera de la carpeta de instalación, en %LOCALAPPDATA%\DragonBase.' -ForegroundColor Yellow
}
finally {
    Pop-Location
}
