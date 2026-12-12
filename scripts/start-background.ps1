$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "Ambiente nao encontrado. Rode primeiro scripts\setup.ps1" -ForegroundColor Yellow
    exit 1
}

$port = 8780
$busy = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
if ($busy) {
    Write-Host "Miko ja esta rodando (PID $($busy.OwningProcess)) em http://127.0.0.1:$port" -ForegroundColor Green
    exit 0
}

if (-not (Test-Path settings.json)) {
    Copy-Item config\settings.example.json settings.json
}

$data = Join-Path $root "data"
New-Item -ItemType Directory -Force $data | Out-Null

$proc = Start-Process -FilePath $python `
    -ArgumentList "-m", "app" `
    -WorkingDirectory $root `
    -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $data "server.log") `
    -RedirectStandardError (Join-Path $data "server.err.log") `
    -PassThru

Start-Sleep -Seconds 4
$listening = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
if (-not $listening) {
    Write-Host "Nao subiu. Veja data\server.err.log" -ForegroundColor Red
    exit 1
}
$url = & $python -c "from app.config import Settings; from app.network import NetworkManager; s=Settings.load(); n=NetworkManager(s); print(('https' if n.is_https else 'http')+'://127.0.0.1:'+str(s.port))"
Write-Host "Miko no ar em $url (PID $($proc.Id))" -ForegroundColor Green
Write-Host "No celular: use o endereco de Configuracoes > Rede local." -ForegroundColor DarkGray
Write-Host "Logs: data\server.log e data\server.err.log" -ForegroundColor DarkGray
