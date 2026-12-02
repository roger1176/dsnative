# Builds an unsigned portable package and optionally a per-user installer.
[CmdletBinding()]
param([string]$InnoCompiler, [string]$PythonExecutable)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$work = Join-Path $root 'build/windows'
$dist = Join-Path $root 'dist/windows'
$venv = Join-Path $work 'venv'
$python = Join-Path $venv 'Scripts/python.exe'

function Invoke-Checked {
    param([string]$Executable, [string[]]$Arguments)
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Executable encerrou com codigo $LASTEXITCODE."
    }
}

if ($PythonExecutable) {
    Invoke-Checked $PythonExecutable @('-m', 'venv', $venv)
} else {
    Invoke-Checked py @('-3.13-64', '-m', 'venv', $venv)
}
Invoke-Checked $python @('-c', "import platform, sys; assert sys.platform == 'win32' and platform.machine() == 'AMD64'")
Invoke-Checked $python @(
    '-m', 'pip', '--disable-pip-version-check', 'install', '--only-binary=:all:', '--require-hashes',
    '-r', (Join-Path $root 'requirements.txt'), '-r', (Join-Path $PSScriptRoot 'windows-build-requirements.txt')
)
Invoke-Checked $python @(
    '-m', 'pip', '--disable-pip-version-check', 'install', '--only-binary=:all:', '--no-binary=proxy-tools',
    '--no-build-isolation', '--require-hashes', '-r', (Join-Path $PSScriptRoot 'windows-desktop-requirements.txt')
)
Invoke-Checked $python @(
    '-m', 'PyInstaller', '--clean', '--noconfirm', '--log-level', 'ERROR',
    '--distpath', $dist, '--workpath', (Join-Path $work 'freeze'),
    (Join-Path $PSScriptRoot 'DSNative.spec')
)

$package = Join-Path $dist 'DSNative'
$licenses = Join-Path $package 'licenses'
New-Item -ItemType Directory -Path $licenses -Force | Out-Null
$basePython = & $python -c 'import sys; print(sys.base_prefix)'
if ($LASTEXITCODE -ne 0) { throw 'Nao foi possivel identificar o runtime Python.' }
Copy-Item (Join-Path $basePython 'LICENSE.txt') (Join-Path $licenses 'Python.txt')
Copy-Item (Join-Path $venv 'Lib/site-packages/hidapi-*.dist-info/licenses') (Join-Path $licenses 'hidapi') -Recurse
Copy-Item (Join-Path $root 'THIRD-PARTY-NOTICES.md') $package
$zip = Join-Path $dist 'DSNative-Windows-x64.zip'
Compress-Archive -Path $package -DestinationPath $zip -Force
Get-FileHash -Path $zip -Algorithm SHA256

if ($InnoCompiler) {
    $version = & $python -c "import sys; from runpy import run_path; print(run_path(sys.argv[1])['__version__'])" (Join-Path $root 'dsnative/__init__.py')
    if ($LASTEXITCODE -ne 0 -or $version -notmatch '^\d+\.\d+\.\d+$') { throw 'Versao DSNative invalida.' }
    Invoke-Checked (Resolve-Path -LiteralPath $InnoCompiler).Path @(
        '/Q', "/DAppVersion=$version", (Join-Path $PSScriptRoot 'DSNative.iss')
    )
    Invoke-Checked $python @(
        '-m', 'PyInstaller', '--clean', '--noconfirm', '--log-level', 'ERROR',
        '--distpath', $dist, '--workpath', (Join-Path $work 'freeze-setup'),
        (Join-Path $PSScriptRoot 'DSNativeSetup.spec')
    )
    Get-FileHash -Path (Join-Path $dist 'DSNative-Setup-Windows-x64.exe') -Algorithm SHA256
}
