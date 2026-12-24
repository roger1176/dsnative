#ifndef AppVersion
  #error "Run Build-Windows.ps1 to supply the DSNative version."
#endif

[Setup]
AppId={{AC4AEC99-2E70-49E7-8662-984EB8F839E0}
AppName=DSNative
AppVersion={#AppVersion}
AppPublisher=DSNative
AppPublisherURL=https://github.com/roger1176/dsnative
AppSupportURL=https://github.com/roger1176/dsnative/issues
VersionInfoDescription=Instalador do DSNative
VersionInfoProductName=DSNative
VersionInfoVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\DSNative
DefaultGroupName=DSNative
OutputDir=..\build\windows\installer
OutputBaseFilename=DSNative.InstallEngine
UninstallDisplayIcon={app}\DSNative.exe
PrivilegesRequired=lowest
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
MinVersion=10.0.22000
WizardStyle=modern dark
SetupIconFile=installer\dsnative.ico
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
Filename: "{app}\DSNative.exe"; Description: "{cm:LaunchProgram,DSNative}"; Flags: nowait postinstall skipifsilent; Check: CanLaunch

[CustomMessages]
ptbr.RecoveryFailed=Feche o DSNative e tente remover novamente. Se a última sessão tiver sido interrompida, abra o app para restaurar o filtro antes de remover.
en.RecoveryFailed=Close DSNative and try uninstalling again. If the last session was interrupted, open the app to restore its filter first.
ptbr.DriverDownloadTitle=Preparando drivers do DualSense
ptbr.DriverDownloadDetail=Baixando os instaladores oficiais necessários para o DSNative.
ptbr.DriverConsent=O DSNative precisa do usbip-win2 e do HidHide. O instalador baixa apenas os drivers que faltam e o Windows pede autorização para instalá-los. Continuar?
ptbr.DriverConsentDeclined=Autorize a instalação dos drivers para continuar.
ptbr.DriverHashFailed=O pacote de %1 não passou na verificação de integridade.
ptbr.DriverLaunchFailed=O Windows não iniciou o instalador de %1. Confira se a autorização foi concedida.
ptbr.DriverInstallFailed=O instalador de %1 encerrou com o código %2.
ptbr.DriverTimedOut=O instalador de %1 não terminou em dois minutos. Feche o DSNative, conclua a instalação do driver oficial e reinicie se for solicitado.
ptbr.DriverWaitFailed=O Windows não confirmou o resultado da instalação de %1.
ptbr.HidHideAutostartKeyFailed=Não foi possível preparar a chave de inicialização do usuário para o atualizador do HidHide.
ptbr.DriverNotFound=Os instaladores terminaram, mas o DSNative não encontrou as duas ferramentas no local esperado.
ptbr.DriverPreparationFailed=Não foi possível preparar os drivers. Confira a conexão e tente novamente.
en.DriverDownloadTitle=Preparing DualSense drivers
en.DriverDownloadDetail=Downloading the official installers required by DSNative.
en.DriverConsent=DSNative requires usbip-win2 and HidHide. Setup downloads the missing drivers and Windows requests permission to install them. Continue?
en.DriverConsentDeclined=Approve driver installation to continue.
en.DriverHashFailed=The %1 package failed its integrity check.
en.DriverLaunchFailed=Windows did not start the %1 installer. Check that permission was granted.
en.DriverInstallFailed=The %1 installer exited with code %2.
en.DriverTimedOut=The %1 installer did not finish within two minutes. Close DSNative setup, finish installing the official driver, and restart if prompted.
en.DriverWaitFailed=Windows could not confirm the result of the %1 installation.
en.HidHideAutostartKeyFailed=Setup could not prepare the user startup registry key for the HidHide updater.
en.DriverNotFound=The installers finished, but DSNative could not find both tools in the expected location.
en.DriverPreparationFailed=Driver setup could not finish. Check the connection and try again.

[Code]
#include "DriverDependencies.iss"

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
