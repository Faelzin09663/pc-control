$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$venvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $venvPython)) { throw 'Execute instalar.ps1 primeiro.' }
& $venvPython -m pip install --require-virtualenv 'pyinstaller>=6.11,<7'
if ($LASTEXITCODE -ne 0) { throw 'Falha ao instalar PyInstaller.' }
& $venvPython -m PyInstaller --noconfirm --windowed --name PC_CONTROL --add-data 'pccontrol/collectors/*.ps1;pccontrol/collectors' --collect-submodules reportlab --hidden-import pynvml run.py
if ($LASTEXITCODE -ne 0) { throw 'Falha na compilacao.' }
Write-Host 'Executavel disponivel em dist\PC_CONTROL\PC_CONTROL.exe' -ForegroundColor Cyan
