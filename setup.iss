; KML 线路布杆工具 安装脚本（Inno Setup 6）
; 遵循 D2W §5.2：应用名/版本/安装目录/桌面快捷方式/开始菜单/卸载入口/中文不乱码

#define MyAppName "KML 线路布杆工具"
#define MyAppVersion "1.6"
#define MyAppExeName "KML线路布杆工具.exe"

[Setup]
AppId={{0A4AC3DE-2DD2-4534-AB76-4B028B8F5452}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} v{#MyAppVersion}
AppPublisher=张俊
DefaultDirName={localappdata}\Programs\KML线路布杆工具
DefaultGroupName=KML 线路布杆工具
UninstallDisplayIcon={app}\{#MyAppExeName}
SetupIconFile=assets\app_icon.ico
Compression=lzma2/max
SolidCompression=yes
OutputDir=dist
OutputBaseFilename=KML线路布杆工具_Setup_v1.6
PrivilegesRequired=lowest
WizardStyle=modern
DisableProgramGroupPage=yes
DisableWelcomePage=no
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "chinesesimp"; MessagesFile: "tools\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式(&D)"; GroupDescription: "附加任务："; Flags: checkedonce

[Files]
Source: "dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "assets\app_icon.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\app_icon.ico"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\app_icon.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "立即运行 {#MyAppName}"; Flags: nowait postinstall skipifsilent