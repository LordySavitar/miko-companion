$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$python = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "Ambiente nao encontrado. Rode primeiro:" -ForegroundColor Yellow
    Write-Host "  powershell -ExecutionPolicy Bypass -File scripts\setup.ps1"
    exit 1
}

if (-not (Test-Path settings.json)) {
    Copy-Item config\settings.example.json settings.json
}

Write-Host "Miko iniciando em http://127.0.0.1:8780" -ForegroundColor Magenta
& $python -m app
