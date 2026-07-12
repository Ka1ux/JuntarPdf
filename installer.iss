; Instalador do JuntaPDF (Inno Setup).
; Gera um Setup que instala em Arquivos de Programas, cria atalho no Menu
; Iniciar (e opcionalmente na Área de Trabalho) e um desinstalador.
; Como usar: instale o Inno Setup (gratuito, https://jrsoftware.org/isdl.php)
; e rode build_installer.bat — ou abra este arquivo no Inno Setup e clique Compile.

#define AppName "JuntaPDF"
#define AppVersion "1.0.0"

[Setup]
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=JuntaPDF
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
UninstallDisplayIcon={app}\JuntaPDF.exe
OutputBaseFilename=JuntaPDF-Setup
OutputDir=installer_output
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupIconFile=icone.ico
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequiredOverridesAllowed=dialog

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na Área de Trabalho"; GroupDescription: "Atalhos adicionais:"

[Files]
Source: "dist\JuntaPDF.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\JuntaPDF.exe"
Name: "{group}\Desinstalar {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\JuntaPDF.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\JuntaPDF.exe"; Description: "Abrir o {#AppName}"; Flags: nowait postinstall skipifsilent
