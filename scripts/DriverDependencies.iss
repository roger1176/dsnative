type
  TShellExecuteInfo = record
    Size: DWORD;
    Mask: ULONG;
    Window: HWND;
    Verb, FileName, Parameters, Directory: String;
    ShowCommand: Integer;
    Instance: HINSTANCE;
    IDList: UINT_PTR;
    ClassName: String;
    ClassKey: HKEY;
    HotKey: DWORD;
    Icon, Process: THandle;
  end;

function ShellExecuteEx(var Info: TShellExecuteInfo): Integer;
  external 'ShellExecuteExW@shell32.dll stdcall setuponly';
function WaitForSingleObject(Handle: THandle; Milliseconds: DWORD): DWORD;
  external 'WaitForSingleObject@kernel32.dll stdcall setuponly';
function GetExitCodeProcess(Process: THandle; var ExitCode: DWORD): Integer;
  external 'GetExitCodeProcess@kernel32.dll stdcall setuponly';
function CloseHandle(Handle: THandle): Integer;
  external 'CloseHandle@kernel32.dll stdcall setuponly';

const
  ShellKeepProcess = $00000040;
  ShellNoAsync = $00000100;
  ShellNoErrorUI = $00000400;
  ProcessSignaled = 0;
  WaitTimeout = 258;
  DriverWaitMs = 120000;
  UsbipFile = 'USBip-0.9.8.1-x64.exe';
  UsbipUrl = 'https://github.com/vadimgrn/usbip-win2/releases/download/v.0.9.8.1/' + UsbipFile;
  UsbipHash = '38cad6d4432b52d5bb9409d9ad03b72fdffc4ada4cd3a48fbeca1a2752a8518a';
  HidHideFile = 'HidHide_1.5.230_x64.exe';
  HidHideUrl = 'https://github.com/nefarius/HidHide/releases/download/v1.5.230.0/' + HidHideFile;
  HidHideHash = 'f4bbbcb82e6258641b887c74bc81c4c5f66e4aa811808dfc304347687b7605f6';
  UserRunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';

var
  DriverDownload: TDownloadWizardPage;
  DriversNeedRestart: Boolean;

function HasUsbip(): Boolean;
begin
  Result := FileExists(ExpandConstant('{commonpf64}\USBip\usbip.exe'));
end;

function HasHidHide(): Boolean;
var
  Folder: String;
begin
  Folder := ExpandConstant('{commonpf64}\Nefarius Software Solutions\HidHide\');
  Result := RegKeyExists(HKLM64, 'SYSTEM\CurrentControlSet\Services\HidHide') and
    (FileExists(Folder + 'HidHideCLI.exe') or FileExists(Folder + 'x64\HidHideCLI.exe'));
end;

procedure PrepareHidHideAutostartKey();
var
  ExitCode: Integer;
begin
  if RegKeyExists(HKCU64, UserRunKey) then
    Exit;

  { The HidHide updater requires this key to exist even on a fresh user profile. }
  if not Exec(ExpandConstant('{sys}\reg.exe'), 'add "HKCU\' + UserRunKey + '" /reg:64 /f',
      '', SW_HIDE, ewWaitUntilTerminated, ExitCode) then
    RaiseException(ExpandConstant('{cm:HidHideAutostartKeyFailed}'));
  if (ExitCode <> 0) or not RegKeyExists(HKCU64, UserRunKey) then
    RaiseException(ExpandConstant('{cm:HidHideAutostartKeyFailed}'));
  Log('Created the user Run registry key for the HidHide updater.');
end;

procedure InitializeWizard();
begin
  DriverDownload := CreateDownloadPage(
    ExpandConstant('{cm:DriverDownloadTitle}'), ExpandConstant('{cm:DriverDownloadDetail}'), nil);
end;

function RunDriver(const Name, PackagePath, Arguments: String): DWORD;
var
  Info: TShellExecuteInfo;
  WaitResult: DWORD;
begin
  { SHELLEXECUTEINFOW is 60 bytes in x86 Setup and 112 in native x64 Setup. }
  if IsCurrentProcess64Bit then
    Info.Size := 112
  else
    Info.Size := 60;
  Info.Mask := ShellKeepProcess or ShellNoAsync or ShellNoErrorUI;
  Info.Window := WizardForm.Handle;
  Info.Verb := 'runas';
  Info.FileName := PackagePath;
  Info.Parameters := Arguments;
  Info.Directory := GetSystemDir;
  Info.ShowCommand := SW_SHOWNORMAL;
  if (ShellExecuteEx(Info) = 0) or (Info.Process = 0) then
    RaiseException(FmtMessage(ExpandConstant('{cm:DriverLaunchFailed}'), [Name]));
  try
    WaitResult := WaitForSingleObject(Info.Process, DriverWaitMs);
    if WaitResult = WaitTimeout then
    begin
      { Let the vendor finish or roll back its elevated transaction. }
      Log('Driver timeout: ' + Name);
      RaiseException(FmtMessage(ExpandConstant('{cm:DriverTimedOut}'), [Name]));
    end;
    if (WaitResult <> ProcessSignaled) or (GetExitCodeProcess(Info.Process, Result) = 0) then
      RaiseException(FmtMessage(ExpandConstant('{cm:DriverWaitFailed}'), [Name]));
  finally
    CloseHandle(Info.Process);
  end;
end;

procedure InstallDriver(const Name, FileName, Digest, Arguments: String);
var
  PackagePath: String;
  PackageLock: TFileStream;
  ExitCode: DWORD;
  UsbipExitCode: Integer;
begin
  PackagePath := ExpandConstant('{tmp}\') + FileName;
  { Keep the verified executable read-only until its elevated process exits. }
  PackageLock := TFileStream.Create(PackagePath, fmOpenRead or fmShareDenyWrite);
  try
    if CompareText(GetSHA256OfFile(PackagePath), Digest) <> 0 then
      RaiseException(FmtMessage(ExpandConstant('{cm:DriverHashFailed}'), [Name]));
    Log('Installing official driver: ' + Name);
    if Name = 'HidHide' then
      ExitCode := RunDriver(Name, PackagePath, Arguments)
    else
    begin
      if not ShellExec('runas', PackagePath, Arguments, ExpandConstant('{sys}'),
          SW_SHOWNORMAL, ewWaitUntilTerminated, UsbipExitCode) then
        RaiseException(FmtMessage(ExpandConstant('{cm:DriverLaunchFailed}'), [Name]));
      ExitCode := UsbipExitCode;
    end;
    Log(Format('%s installer exit code: %d', [Name, ExitCode]));
    if ExitCode = 3010 then
      DriversNeedRestart := True
    else if ExitCode <> 0 then
      RaiseException(FmtMessage(ExpandConstant('{cm:DriverInstallFailed}'), [Name, IntToStr(ExitCode)]));
  finally
    PackageLock.Free;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  NeedUsbip, NeedHidHide: Boolean;
  HidHideLog: String;
begin
  Result := '';
  NeedUsbip := not HasUsbip();
  NeedHidHide := not HasHidHide();
  if not (NeedUsbip or NeedHidHide) then
    Exit;

  if not WizardSilent() and
      (SuppressibleMsgBox(ExpandConstant('{cm:DriverConsent}'), mbConfirmation, MB_OKCANCEL, IDCANCEL) <> IDOK) then
  begin
    Result := ExpandConstant('{cm:DriverConsentDeclined}');
    Exit;
  end;

  try
    DriverDownload.Clear;
    if NeedUsbip then
      DriverDownload.Add(UsbipUrl, UsbipFile, UsbipHash);
    if NeedHidHide then
      DriverDownload.Add(HidHideUrl, HidHideFile, HidHideHash);
    DriverDownload.Show;
    try
      DriverDownload.Download;
    finally
      DriverDownload.Hide;
    end;
    if NeedUsbip then
      InstallDriver('usbip-win2', UsbipFile, UsbipHash,
        '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /RESTARTEXITCODE=3010 /MERGETASKS=!desktopicon');
    if NeedHidHide then
    begin
      PrepareHidHideAutostartKey();
      HidHideLog := ExpandConstant('{tmp}\HidHide-install.log');
      Log('HidHide installation log: ' + HidHideLog);
      InstallDriver('HidHide', HidHideFile, HidHideHash, '/exenoui /qn /norestart /L*v "' + HidHideLog + '"');
    end;
    if not (HasUsbip() and HasHidHide()) then
      RaiseException(ExpandConstant('{cm:DriverNotFound}'));
  except
    Log('Driver preparation failed: ' + GetExceptionMessage);
    Result := ExpandConstant('{cm:DriverPreparationFailed}') + #13#10#13#10 + GetExceptionMessage;
  end;
end;

function NeedRestart(): Boolean;
begin
  Result := DriversNeedRestart;
end;

function CanLaunch(): Boolean;
begin
  Result := not DriversNeedRestart;
end;
