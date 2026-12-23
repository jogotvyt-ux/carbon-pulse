; Carbon Pulse - instalador Inno Setup
; Uso: ISCC.exe /DAppVersion=0.2 /DSourceExe="...CarbonPulse.exe" /DOutputDir="..." setup.iss

#define AppName "Carbon Pulse"
#define Publisher "@estais_bem_morto"
#ifndef AppVersion
  #define AppVersion "0.2"
#endif
#ifndef SourceExe
  #define SourceExe "..\CarbonPulse.exe"
#endif
#ifndef OutputDir
  #define OutputDir "."
#endif
#ifndef Edition
  #define Edition "gratis"
#endif
#ifndef EditionLabel
  #define EditionLabel "Gratis"
#endif

[Setup]
AppId={{C4rb0n-Pu1se-2026-N4t41}}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} v{#AppVersion} - {#EditionLabel}
AppPublisher={#Publisher}
DefaultDirName={localappdata}\Programs\Carbon Pulse
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir={#OutputDir}
OutputBaseFilename=Setup-CarbonPulse-v{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
LicenseFile=TERMOS.txt
SetupIconFile=..\assets\carbonpulse.ico
UninstallDisplayIcon={app}\CarbonPulse.exe
WizardImageStretch=no

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na Área de Trabalho"; GroupDescription: "Atalhos:"

[Files]
Source: "{#SourceExe}"; DestDir: "{app}"; DestName: "CarbonPulse.exe"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\CarbonPulse.exe"
Name: "{group}\Desinstalar {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\CarbonPulse.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\CarbonPulse.exe"; Description: "Abrir o {#AppName} agora"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    SaveStringToFile(ExpandConstant('{app}\edition.txt'), '{#Edition}', False);
end;
