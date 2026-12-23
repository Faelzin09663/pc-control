$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$venvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $venvPython)) {
    $candidates = @(
        (Join-Path $env:LOCALAPPDATA 'Python\pythoncore-3.13-64\python.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe')
    )
    $commands = Get-Command python3.13.exe, python3.12.exe, python3.14.exe, python.exe -All -ErrorAction SilentlyContinue
    $candidates += @($commands | Where-Object {$_.Source -notlike '*\Microsoft\WindowsApps\*'} | Select-Object -ExpandProperty Source)
    $basePython = $null
    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate) {
            & $candidate -c 'import sys; sys.exit(0 if sys.version_info >= (3,12) else 1)' 2>$null
            if ($LASTEXITCODE -eq 0) { $basePython=$candidate; break }
        }
    }
    if (-not $basePython) { throw 'Instale Python 3.12 ou superior de python.org, com pip, e execute novamente.' }
    & $basePython -m venv (Join-Path $PSScriptRoot '.venv')
    if ($LASTEXITCODE -ne 0) { throw 'Falha ao criar o ambiente virtual.' }
}
& $venvPython -m pip install --require-virtualenv -r (Join-Path $PSScriptRoot 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Falha ao instalar dependências. Confira a conexão e tente novamente.' }
Write-Host ''
Write-Host 'PC CONTROL instalado. Abra PC CONTROL.cmd para iniciar.' -ForegroundColor Cyan
