#ifndef ClientDir
  #error ClientDir is required
#endif
#ifndef ClientVersion
  #error ClientVersion is required
#endif

[Setup]
AppId={{A448C431-55EA-46D6-8335-B480457D6B66}
AppName=Death Rally Online
AppVersion={#ClientVersion}
AppPublisher=Death Rally Online contributors
AppPublisherURL=https://github.com/Loremorian/death-rally-online
DefaultDirName={localappdata}\Programs\Death Rally Online
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
UninstallDisplayIcon={app}\DreeClient.exe
OutputBaseFilename=Death-Rally-Online-{#ClientVersion}-Windows-Setup

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[Files]
Source: "{#ClientDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Death Rally Online"; Filename: "{app}\DreeClient.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\Death Rally Online"; Filename: "{app}\DreeClient.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\DreeClient.exe"; Description: "{cm:LaunchProgram,Death Rally Online}"; Flags: nowait postinstall skipifsilent
