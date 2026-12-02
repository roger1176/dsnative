[Setup]
AppId={{AC4AEC99-2E70-49E7-8662-984EB8F839E0}
AppName=DSNative
AppVersion=0.1.0
DefaultDirName={localappdata}\Programs\DSNative
DefaultGroupName=DSNative
OutputDir=..\dist\windows
OutputBaseFilename=DSNative-Setup-Windows-x64
UninstallDisplayIcon={app}\DSNative.exe
PrivilegesRequired=lowest
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
MinVersion=10.0.22000
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
DisableProgramGroupPage=yes

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "..\dist\windows\DSNative\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\DSNative"; Filename: "{app}\DSNative.exe"

[Run]
Filename: "{app}\DSNative.exe"; Description: "{cm:LaunchProgram,DSNative}"; Flags: nowait postinstall skipifsilent

[CustomMessages]
ptbr.RecoveryFailed=Feche o DSNative e tente remover novamente. Se a última sessão tiver sido interrompida, abra o app para restaurar o filtro antes de remover.
en.RecoveryFailed=Close DSNative and try uninstalling again. If the last session was interrupted, open the app to restore its filter first.

[Code]
function InitializeUninstall(): Boolean;
var
  Bridge: String;
  ExitCode: Integer;
begin
  Bridge := ExpandConstant('{app}\DSNativeBridge.exe');
  if FileExists(Bridge) then
    Result := Exec(Bridge, 'recover', '', SW_HIDE, ewWaitUntilTerminated, ExitCode) and (ExitCode = 0)
  else
    Result := not FileExists(ExpandConstant('{localappdata}\DSNative\connection.json'));
  if not Result then
    SuppressibleMsgBox(ExpandConstant('{cm:RecoveryFailed}'), mbError, MB_OK, IDOK);
end;
