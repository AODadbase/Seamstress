; Inno Setup 脚本：生成 Seamstress-Setup.exe（无需管理员权限，安装到当前用户）
[Setup]
AppName=Seamstress
#ifndef AppVer
#define AppVer "2.0.2"
#endif
AppVersion={#AppVer}
AppPublisher=Seamstress
DefaultDirName={localappdata}\Programs\Seamstress
DefaultGroupName=Seamstress
PrivilegesRequired=lowest
OutputDir=..\..\dist
OutputBaseFilename=Seamstress-Setup
SetupIconFile=..\assets\Seamstress.ico
UninstallDisplayIcon={app}\Seamstress.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"

[Files]
Source: "..\..\dist\Seamstress\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\Seamstress"; Filename: "{app}\Seamstress.exe"
Name: "{userdesktop}\Seamstress"; Filename: "{app}\Seamstress.exe"; Tasks: desktopicon

[Registry]
; seamstress:// 链接（Pengu 插件用它唤起 Seamstress）
Root: HKCU; Subkey: "Software\Classes\seamstress"; ValueType: string; ValueName: ""; ValueData: "URL:Seamstress"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\seamstress"; ValueType: string; ValueName: "URL Protocol"; ValueData: ""
Root: HKCU; Subkey: "Software\Classes\seamstress\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\Seamstress.exe"" ""%1"""

[Run]
Filename: "{app}\Seamstress.exe"; Description: "Launch Seamstress"; Flags: postinstall nowait skipifsilent
Filename: "{app}\Seamstress.exe"; Flags: nowait; Check: WizardSilent
