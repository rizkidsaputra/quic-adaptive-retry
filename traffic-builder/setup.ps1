$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Pembuatan virtual environment gagal.' }
    & .\.venv\Scripts\python.exe -m pip install -r requirements-windows.lock
    if ($LASTEXITCODE -ne 0) { throw 'Instalasi dependensi gagal.' }
    Write-Host 'Traffic builder siap: traffic-builder\.venv\Scripts\python.exe'
} finally {
    Pop-Location
}
