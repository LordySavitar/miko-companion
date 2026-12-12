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

$url = & $python -c "from app.config import Settings; from app.network import NetworkManager; s=Settings.load(); n=NetworkManager(s); print(('https' if n.is_https else 'http')+'://127.0.0.1:'+str(s.port))"
Write-Host "Miko iniciando em $url" -ForegroundColor Magenta
Write-Host "No celular: use o endereco de Configuracoes > Rede local." -ForegroundColor DarkGray
& $python -m app
