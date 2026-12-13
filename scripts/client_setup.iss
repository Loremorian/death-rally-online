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
LanguageDetectionMethod=uilanguage
ShowLanguageDialog=auto
Compression=lzma2
SolidCompression=yes
SetupIconFile={#ClientDir}\DR.ICO
UninstallDisplayIcon={app}\DR.ICO
OutputBaseFilename=Death-Rally-Online-{#ClientVersion}-Windows-Setup

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "chinesesimplified"; MessagesFile: "setup-languages\ChineseSimplified.isl"
Name: "chinesetraditional"; MessagesFile: "setup-languages\ChineseTraditional.isl"
Name: "arabic"; MessagesFile: "compiler:Languages\Arabic.isl"
Name: "armenian"; MessagesFile: "compiler:Languages\Armenian.isl"
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "bulgarian"; MessagesFile: "compiler:Languages\Bulgarian.isl"
Name: "catalan"; MessagesFile: "compiler:Languages\Catalan.isl"
Name: "corsican"; MessagesFile: "compiler:Languages\Corsican.isl"
Name: "czech"; MessagesFile: "compiler:Languages\Czech.isl"
Name: "danish"; MessagesFile: "compiler:Languages\Danish.isl"
Name: "dutch"; MessagesFile: "compiler:Languages\Dutch.isl"
Name: "finnish"; MessagesFile: "compiler:Languages\Finnish.isl"
Name: "french"; MessagesFile: "compiler:Languages\French.isl"
Name: "german"; MessagesFile: "compiler:Languages\German.isl"
Name: "hebrew"; MessagesFile: "compiler:Languages\Hebrew.isl"
Name: "hungarian"; MessagesFile: "compiler:Languages\Hungarian.isl"
Name: "italian"; MessagesFile: "compiler:Languages\Italian.isl"
Name: "japanese"; MessagesFile: "compiler:Languages\Japanese.isl"
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"
Name: "norwegian"; MessagesFile: "compiler:Languages\Norwegian.isl"
Name: "polish"; MessagesFile: "compiler:Languages\Polish.isl"
Name: "portuguese"; MessagesFile: "compiler:Languages\Portuguese.isl"
Name: "slovak"; MessagesFile: "compiler:Languages\Slovak.isl"
Name: "slovenian"; MessagesFile: "compiler:Languages\Slovenian.isl"
Name: "swedish"; MessagesFile: "compiler:Languages\Swedish.isl"
Name: "tamil"; MessagesFile: "compiler:Languages\Tamil.isl"
Name: "thai"; MessagesFile: "compiler:Languages\Thai.isl"
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "ukrainian"; MessagesFile: "compiler:Languages\Ukrainian.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[Files]
Source: "{#ClientDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "setup-graphics.ini"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Death Rally Online"; Filename: "{app}\DreeClient.exe"; WorkingDir: "{app}"; IconFilename: "{app}\DR.ICO"
Name: "{autodesktop}\Death Rally Online"; Filename: "{app}\DreeClient.exe"; WorkingDir: "{app}"; IconFilename: "{app}\DR.ICO"; Tasks: desktopicon

[Run]
Filename: "{app}\DreeClient.exe"; Description: "{cm:LaunchProgram,Death Rally Online}"; Flags: nowait postinstall skipifsilent
