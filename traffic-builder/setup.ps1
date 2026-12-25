$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    $pyCmd = $null
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $pyCmd = @('py', '-3')
    } elseif (Get-Command python -ErrorAction SilentlyContinue) {
        $pyCmd = @('python')
    } else {
        throw 'Python 3 tidak ditemukan di PATH. Pasang Python 3.11+ terlebih dahulu.'
    }

    if ($pyCmd.Length -eq 2) {
        & $pyCmd[0] $pyCmd[1] -m venv .venv
    } else {
        & $pyCmd[0] -m venv .venv
    }
    if ($LASTEXITCODE -ne 0) { throw 'Pembuatan virtual environment gagal.' }

    & .\.venv\Scripts\python.exe -m pip install --upgrade pip
    & .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw 'Instalasi dependensi gagal.' }
    Write-Host 'Traffic builder siap: traffic-builder\.venv\Scripts\python.exe'
} finally {
    Pop-Location
}
