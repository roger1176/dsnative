const
  UsbipFile = 'USBip-0.9.8.1-x64.exe';
  UsbipUrl = 'https://github.com/vadimgrn/usbip-win2/releases/download/v.0.9.8.1/' + UsbipFile;
  UsbipHash = '38cad6d4432b52d5bb9409d9ad03b72fdffc4ada4cd3a48fbeca1a2752a8518a';
  HidHideFile = 'HidHide_1.5.230_x64.exe';
  HidHideUrl = 'https://github.com/nefarius/HidHide/releases/download/v1.5.230.0/' + HidHideFile;
  HidHideHash = 'f4bbbcb82e6258641b887c74bc81c4c5f66e4aa811808dfc304347687b7605f6';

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
  Result := FileExists(Folder + 'HidHideCLI.exe') or FileExists(Folder + 'x64\HidHideCLI.exe');
end;

procedure InitializeWizard();
begin
  DriverDownload := CreateDownloadPage(
    ExpandConstant('{cm:DriverDownloadTitle}'), ExpandConstant('{cm:DriverDownloadDetail}'), nil);
end;

procedure InstallDriver(const Name, FileName, Digest, Arguments: String);
var
  PackagePath: String;
  PackageLock: TFileStream;
  ExitCode: Integer;
begin
  PackagePath := ExpandConstant('{tmp}\') + FileName;
  { Keep the verified executable read-only until its elevated process exits. }
  PackageLock := TFileStream.Create(PackagePath, fmOpenRead or fmShareDenyWrite);
  try
    if CompareText(GetSHA256OfFile(PackagePath), Digest) <> 0 then
      RaiseException(FmtMessage(ExpandConstant('{cm:DriverHashFailed}'), [Name]));
    Log('Installing official driver: ' + Name);
    if not ShellExec('runas', PackagePath, Arguments, ExpandConstant('{sys}'),
        SW_SHOWNORMAL, ewWaitUntilTerminated, ExitCode) then
      RaiseException(FmtMessage(ExpandConstant('{cm:DriverLaunchFailed}'), [Name]));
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
