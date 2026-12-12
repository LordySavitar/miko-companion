$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "Ambiente nao encontrado." -ForegroundColor Red
    exit 1
}

& $python -c "from app.config import Settings; s=Settings.load(); s.save_network(enabled=False, https=False, certfile=s.network.certfile, keyfile=s.network.keyfile, hostname=s.network.hostname); print('rede desativada')"

$isAdmin = ([Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator
)
if ($isAdmin) {
    Remove-NetFirewallRule -DisplayName "Miko (LAN)" -ErrorAction SilentlyContinue
    Write-Host "Regra de firewall removida." -ForegroundColor Green
}

Write-Host "A Miko volta a aceitar apenas este PC. Reinicie o servidor:" -ForegroundColor Cyan
Write-Host "  scripts\stop.ps1 ; scripts\start-background.ps1"
