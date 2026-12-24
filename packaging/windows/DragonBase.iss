#define MyAppName "DragonBase"
#define MyAppVersion "0.9.3"
#define MyAppPublisher "DragonBase"
#define MyAppExeName "DragonBaseLauncher.exe"

[Setup]
AppId={{2ABEA58B-7A73-4A89-A8AF-DA5A4B8F75CE}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\DragonBase
DefaultGroupName=DragonBase
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=output
OutputBaseFilename=DragonBaseSetup-0.9.3
SetupIconFile=..\..\DragonBase_Dragon_Icon.ico
UninstallDisplayIcon={app}\DragonBase_Dragon_Icon.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "Crear acceso directo en el escritorio"; GroupDescription: "Accesos directos:"; Flags: unchecked

[Files]
Source: "build\DragonBaseLauncher.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\requirements.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\requirements-dev.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\.env.example"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\DragonBase_Dragon_Icon.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\DragonBase_Dragon_Icon.png"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\DragonBase_Dragon_Icon.svg"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\branding\*"; DestDir: "{app}\branding"; Flags: ignoreversion recursesubdirs
Source: "..\..\app\*"; DestDir: "{app}\app"; Flags: ignoreversion recursesubdirs; Excludes: "__pycache__\*,*.pyc"
Source: "..\..\frontend\*"; DestDir: "{app}\frontend"; Flags: ignoreversion recursesubdirs
Source: "..\..\sdk\*"; DestDir: "{app}\sdk"; Flags: ignoreversion recursesubdirs
Source: "..\..\database\*"; DestDir: "{app}\database"; Flags: ignoreversion recursesubdirs
Source: "..\..\scripts\*"; DestDir: "{app}\scripts"; Flags: ignoreversion recursesubdirs; Excludes: "__pycache__\*,*.pyc"
Source: "..\..\INICIAR_DRAGONBASE.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\PARAR_DRAGONBASE.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\CONFIGURAR_DRAGONBASE.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\RESPALDAR_DRAGONBASE.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\VER_CLAVE.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\VER_LOGS.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\ABRIR_API_DOCS.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\PRUEBA_ENGINE.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\PRUEBA_PLATAFORMA.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\MIGRAR_DRAGONBASE_MULTIUSUARIO.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\tests\*"; DestDir: "{app}\tests"; Flags: ignoreversion recursesubdirs; Excludes: "__pycache__\*,*.pyc,.pytest_cache\*"
Source: "..\..\docs\*"; DestDir: "{app}\docs"; Flags: ignoreversion recursesubdirs

[Icons]
Name: "{group}\DragonBase Studio"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\DragonBase_Dragon_Icon.ico"
Name: "{autodesktop}\DragonBase Studio"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon; IconFilename: "{app}\DragonBase_Dragon_Icon.ico"
Name: "{group}\Detener DragonBase API"; Filename: "{app}\{#MyAppExeName}"; Parameters: "--stop"; IconFilename: "{app}\DragonBase_Dragon_Icon.ico"
Name: "{group}\Configurar DragonBase"; Filename: "{app}\CONFIGURAR_DRAGONBASE.bat"
Name: "{group}\Migrar DragonBase Multiusuario"; Filename: "{app}\MIGRAR_DRAGONBASE_MULTIUSUARIO.bat"
Name: "{group}\Documentación API"; Filename: "http://127.0.0.1:8765/docs"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Abrir DragonBase Studio"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\{#MyAppExeName}"; Parameters: "--stop"; Flags: runhidden waituntilterminated skipifdoesntexist
