$ErrorActionPreference = "SilentlyContinue"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $root "venv\Scripts\python.exe"

Get-CimInstance Win32_Process |
    Where-Object {
        $_.CommandLine -and
        $_.CommandLine -match [regex]::Escape($root) -and
        $_.CommandLine -match "app.py"
    } |
    ForEach-Object {
        Stop-Process -Id $_.ProcessId -Force
    }

Write-Output "Stopped local OnTarget processes."
