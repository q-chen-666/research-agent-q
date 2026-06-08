$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $root "venv\Scripts\python.exe"
$logs = Join-Path $root "logs"

if (-not (Test-Path $python)) {
    throw "Virtual environment not found at $python"
}

New-Item -ItemType Directory -Force -Path (Join-Path $root "data") | Out-Null
New-Item -ItemType Directory -Force -Path $logs | Out-Null

# Stop any previous local app.py process for this workspace before starting a new one.
Get-CimInstance Win32_Process |
    Where-Object {
        $_.CommandLine -and
        $_.CommandLine -match [regex]::Escape($root) -and
        $_.CommandLine -match "app.py"
    } |
    ForEach-Object {
        Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
    }

$cmd = "Set-Location '$root'; & '$python' app.py *> '" + (Join-Path $logs "app.log") + "'"

Start-Process `
    -FilePath "powershell.exe" `
    -ArgumentList "-NoProfile", "-WindowStyle", "Hidden", "-Command", $cmd `
    -WorkingDirectory $root `
    -WindowStyle Hidden

Write-Output "OnTarget starting at http://127.0.0.1:5500"
