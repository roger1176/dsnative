# Compile the installer. Run without BuildOnly on a disposable Windows VM.
[CmdletBinding()]
param([switch]$BuildOnly)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$root = Split-Path $PSScriptRoot -Parent
$work = Join-Path $env:RUNNER_TEMP 'dsnative-clean-setup'
$compiler = Join-Path $work 'Inno Setup'
$target = Join-Path $work 'DSNative'
$services = 'usbip2_ude', 'HidHide' | ForEach-Object { "HKLM:\SYSTEM\CurrentControlSet\Services\$_" }
$programs = $env:ProgramFiles
$usbip = Join-Path $programs 'USBip/usbip.exe'
$hidhide = Join-Path $programs 'Nefarius Software Solutions/HidHide'

function Invoke-Installer {
    param([string]$Executable, [string[]]$Arguments)
    $label = Split-Path $Executable -Leaf
    Write-Host "Launching $label"
    $process = Start-Process -FilePath $Executable -ArgumentList $Arguments -PassThru
    if (!$process.WaitForExit(300000)) {
        throw "$label did not exit within five minutes."
    }
    Write-Host "$label exited with $($process.ExitCode)"
    return $process.ExitCode
}

if (!$BuildOnly -and (($services | Where-Object { Test-Path $_ }) -or
    (Test-Path $usbip) -or (Test-Path $hidhide))) {
    throw 'The clean setup test requires a VM without the DSNative drivers.'
}
New-Item -ItemType Directory -Path $work | Out-Null
$download = Join-Path $work 'innosetup.exe'
$url = 'https://github.com/jrsoftware/issrc/releases/download/is-7_1_1/innosetup-7.1.1-x64.exe'
Invoke-WebRequest -UseBasicParsing $url -OutFile $download
if ((Get-FileHash $download -Algorithm SHA256).Hash -ne '8A5A6711C3766A6E5FB74F280BA0E3551E719CE94538D901FDBD1F8F9920B3F0' -or
    (Get-AuthenticodeSignature $download).Status -ne 'Valid') {
    throw 'Inno Setup did not pass integrity verification.'
}
$silent = @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART')
$compilerExit = Invoke-Installer $download ($silent + @('/CURRENTUSER', '/NOICONS', ('/DIR="' + $compiler + '"')))
if ($compilerExit -ne 0) { throw "Inno Setup installation failed ($compilerExit)." }
& (Join-Path $PSScriptRoot 'Build-Windows.ps1') -PythonExecutable (Get-Command python.exe).Source -InnoCompiler (Join-Path $compiler 'ISCC.exe')

$setup = Join-Path $root 'dist/windows/DSNative-Setup-Windows-x64.exe'
if (!(Test-Path $setup)) { throw 'The DSNative installer was not generated.' }
if ($BuildOnly) { return }

$bridge = Join-Path $target 'DSNativeBridge.exe'
$userRunKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
$hadUserRunKey = Test-Path -LiteralPath $userRunKey
Write-Host "User Run registry key present before installation: $hadUserRunKey"
foreach ($attempt in 1, 2) {
    $log = Join-Path $work "setup-$attempt.log"
    try {
        $code = Invoke-Installer $setup ($silent + @('/RESTARTEXITCODE=3010', ('/DIR="' + $target + '"'), ('/LOG="' + $log + '"')))
        if ($code -notin @(0, 3010) -or !(Test-Path $bridge)) { throw "DSNative setup failed ($code)." }
    } catch {
        if (Test-Path $log) {
            Get-Content $log -Tail 25 | Write-Host
            $msiLog = Select-String -Path $log -Pattern 'HidHide installation log: (.+)$' | Select-Object -Last 1
            if ($msiLog) {
                $msiPath = $msiLog.Matches[0].Groups[1].Value
                if (Test-Path -LiteralPath $msiPath) { Get-Content -LiteralPath $msiPath -Tail 30 | Write-Host }
            }
        }
        Get-Process 'nefarius_HidHide_Updater', 'msiexec' -ErrorAction SilentlyContinue |
            Select-Object Name, Id, SessionId, MainWindowTitle | Format-Table | Out-String | Write-Host
        foreach ($updater in Get-Process 'nefarius_HidHide_Updater' -ErrorAction SilentlyContinue) {
            if (!$updater.MainWindowHandle) { continue }
            try {
                Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
                $window = [System.Windows.Automation.AutomationElement]::FromHandle($updater.MainWindowHandle)
                $elements = $window.FindAll(
                    [System.Windows.Automation.TreeScope]::Descendants,
                    [System.Windows.Automation.Condition]::TrueCondition)
                $elements | ForEach-Object { $_.Current.Name } |
                    Where-Object { $_ } | Select-Object -Unique | Write-Host
            } catch {
                Write-Warning "Could not read HidHide updater dialog: $_"
            }
        }
        throw
    }
    $driverLog = Select-String -Path $log -Pattern 'Installing official driver|installer exit code|Driver preparation failed'
    $driverLog | ForEach-Object { Write-Host $_.Line }
    if ($attempt -eq 1 -and @($driverLog | Where-Object Line -Match 'Installing official driver').Count -ne 2) {
        throw 'Setup did not launch both verified driver installers.'
    }
    if ($attempt -eq 1 -and !$hadUserRunKey -and
        (!(Test-Path -LiteralPath $userRunKey) -or !(Select-String -Path $log -SimpleMatch 'Created the user Run registry key for the HidHide updater.'))) {
        throw 'Setup did not prepare the missing startup registry key for HidHide.'
    }
    if ($attempt -eq 2 -and $driverLog) { throw 'Setup tried to reinstall an existing driver.' }
}

$registered = @($services | Where-Object { Test-Path $_ })
if ($registered.Count -ne 2 -or !(Test-Path $usbip) -or
    (!(Test-Path (Join-Path $hidhide 'HidHideCLI.exe')) -and !(Test-Path (Join-Path $hidhide 'x64/HidHideCLI.exe')))) {
    throw 'The driver packages or command-line tools were not registered.'
}
& $bridge preview --print-url
if ($LASTEXITCODE -ne 0) { throw 'The packaged application could not find its preview.' }
$uninstallExit = Invoke-Installer (Join-Path $target 'unins000.exe') $silent
if ($uninstallExit -ne 0 -or (Test-Path $bridge) -or @($services | Where-Object { Test-Path $_ }).Count -ne 2) {
    throw 'Uninstall did not remove the app while preserving the drivers.'
}
