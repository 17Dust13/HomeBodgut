#define AppName "HomeBudget"
#ifndef AppVersion
#define AppVersion "1.0.0"
#endif
#define AppPublisher "HomeBudget"

[Setup]
AppId={{61F8AA29-0672-4D0F-B67C-098E6703A64E}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={localappdata}\Programs\HomeBudget
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\HomeBudget.exe
SetupIconFile=..\assets\homebudget.ico
OutputDir=..\dist\installer
OutputBaseFilename=HomeBudget-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "desktopicon"; Description: "Создать ярлык на рабочем столе"; \
    GroupDescription: "Дополнительные значки:"; Flags: checkedonce

[Files]
Source: "..\dist\HomeBudget\*"; DestDir: "{app}"; \
    Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\HomeBudget.exe"; \
    WorkingDir: "{app}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\HomeBudget.exe"; \
    WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\HomeBudget.exe"; Description: "Запустить HomeBudget"; \
    WorkingDir: "{app}"; Flags: nowait
