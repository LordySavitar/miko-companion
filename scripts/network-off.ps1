$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "Ambiente nao encontrado." -ForegroundColor Red
    exit 1
}

& $python -c "from app.config import Settings; from app.network import NetworkManager; s=Settings.load(); n=NetworkManager(s); n.revoke_all(); s.save_network(enabled=False, https=False, certfile=s.network.certfile, keyfile=s.network.keyfile, hostname=s.network.hostname); print('rede desativada e aparelhos revogados')"

$isAdmin = ([Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator
)
if ($isAdmin) {
    Remove-NetFirewallRule -DisplayName "Miko (LAN)" -ErrorAction SilentlyContinue
    Remove-NetFirewallRule -DisplayName "Miko mDNS" -ErrorAction SilentlyContinue
    Write-Host "Regras de firewall removidas." -ForegroundColor Green
}

Write-Host "A Miko volta a aceitar apenas este PC. Reinicie o servidor:" -ForegroundColor Cyan
Write-Host "  scripts\stop.ps1 ; scripts\start-background.ps1"
