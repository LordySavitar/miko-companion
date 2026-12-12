param(
    [switch]$SkipFirewall,
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "Ambiente nao encontrado. Rode scripts\setup.ps1 primeiro." -ForegroundColor Red
    exit 1
}

function Find-Mkcert {
    $cmd = Get-Command mkcert -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $links = Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Links\mkcert.exe"
    if (Test-Path $links) { return $links }
    $packages = Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Packages"
    if (Test-Path $packages) {
        $found = Get-ChildItem $packages -Filter "mkcert.exe" -Recurse -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if ($found) { return $found.FullName }
    }
    return $null
}

# ---------------------------------------------------------------- IP da LAN
$ip = $null
try {
    $cfg = Get-NetIPConfiguration | Where-Object {
        $_.IPv4DefaultGateway -ne $null -and $_.IPv4Address.IPAddress -notlike "169.254.*"
    } | Select-Object -First 1
    if ($cfg) { $ip = @($cfg.IPv4Address)[0].IPAddress }
} catch {
    $ip = $null
}
if (-not $ip) {
    try {
        $ip = (Get-NetIPAddress -AddressFamily IPv4 |
            Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" } |
            Select-Object -First 1).IPAddress
    } catch {
        $ip = $null
    }
}
if (-not $ip) {
    Write-Host "Nao consegui detectar o IP da rede. Confira se o Wi-Fi/cabo esta conectado." -ForegroundColor Red
    exit 1
}
Write-Host "IP detectado: $ip" -ForegroundColor Cyan

# ------------------------------------------------------------------- mkcert
$mkcert = Find-Mkcert
if (-not $mkcert) {
    Write-Host "mkcert nao encontrado. Ele gera o certificado local confiavel." -ForegroundColor Yellow
    $answer = Read-Host "Instalar agora com winget? [s/N]"
    if ($answer -match "^[sS]") {
        winget install --id FiloSottile.mkcert -e --accept-source-agreements --accept-package-agreements
        $mkcert = Find-Mkcert
    }
}
if (-not $mkcert) {
    Write-Host "Instale o mkcert e abra um novo terminal:" -ForegroundColor Red
    Write-Host "  winget install FiloSottile.mkcert" -ForegroundColor DarkGray
    exit 1
}

$certDir = Join-Path $root "data\certs"
New-Item -ItemType Directory -Force $certDir | Out-Null
$cert = Join-Path $certDir "miko.pem"
$key = Join-Path $certDir "miko-key.pem"

Write-Host "Instalando a autoridade local do mkcert (uma vez)..." -ForegroundColor Cyan
& $mkcert -install
if ($LASTEXITCODE -ne 0) {
    Write-Host "mkcert -install falhou. Rode este script como administrador." -ForegroundColor Red
    exit 1
}

Write-Host "Gerando certificado para $ip, miko.local, localhost..." -ForegroundColor Cyan
& $mkcert -cert-file $cert -key-file $key $ip "miko.local" "localhost" "127.0.0.1"
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $cert) -or -not (Test-Path $key)) {
    Write-Host "Nao consegui gerar o certificado." -ForegroundColor Red
    exit 1
}

$caRoot = (& $mkcert -CAROOT).Trim()
$caFile = Join-Path $caRoot "rootCA.pem"
if (Test-Path $caFile) {
    Copy-Item $caFile (Join-Path $certDir "rootCA.pem") -Force
    Write-Host "CA copiada para data\certs\rootCA.pem" -ForegroundColor Green
}

# QR opcional (segno)
& $python -m pip install -r requirements-network.txt --quiet
if ($LASTEXITCODE -ne 0) {
    Write-Host "Aviso: nao consegui instalar o segno (QR). O codigo de 6 digitos continua funcionando." -ForegroundColor Yellow
}

# --------------------------------------------------------------- configuraÃ§Ã£o
& $python -c "from app.config import Settings; s=Settings.load(); s.save_network(enabled=True, https=True, certfile='data/certs/miko.pem', keyfile='data/certs/miko-key.pem', hostname='miko.local'); print('config ok')"
if ($LASTEXITCODE -ne 0) {
    Write-Host "Nao consegui salvar a configuracao." -ForegroundColor Red
    exit 1
}
$port = (& $python -c "from app.config import Settings; print(Settings.load().port)").Trim()
if (-not $port) { $port = "8780" }

# ------------------------------------------------------------------ firewall
if (-not $SkipFirewall) {
    $isAdmin = ([Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator
    )
    if ($isAdmin) {
        Remove-NetFirewallRule -DisplayName "Miko (LAN)" -ErrorAction SilentlyContinue
        New-NetFirewallRule -DisplayName "Miko (LAN)" -Direction Inbound -Action Allow `
            -Protocol TCP -LocalPort $port -Profile Private | Out-Null
        Write-Host "Firewall liberado na rede privada." -ForegroundColor Green
    } else {
        Write-Host "Firewall nao alterado (precisa de admin). Rode no PowerShell admin:" -ForegroundColor Yellow
        Write-Host "  New-NetFirewallRule -DisplayName ""Miko (LAN)"" -Direction Inbound -Action Allow -Protocol TCP -LocalPort $port -Profile Private" -ForegroundColor DarkGray
    }
}

Write-Host ""
Write-Host "Rede local configurada." -ForegroundColor Green
Write-Host "No PC:      https://127.0.0.1:$port"
Write-Host "No celular: https://${ip}:$port"
Write-Host ""
Write-Host "1) Instale data\certs\rootCA.pem no celular (uma vez):" -ForegroundColor Cyan
Write-Host "   Android: Configuracoes > Seguranca > Criptografia e credenciais > Instalar certificado > CA"
Write-Host "   iPhone:  envie/baixe o rootCA.pem, instale o perfil e ative em"
Write-Host "            Ajustes > Geral > Sobre > Confianca em certificados"
Write-Host "2) Reinicie o servidor: scripts\stop.ps1 ; scripts\start-background.ps1"
Write-Host "3) Abra https://${ip}:$port no celular e gere o codigo em Configuracoes > Rede local."
Write-Host ""
Write-Host "Dica: rode scripts\serve-ca.ps1 para baixar a CA pelo celular na rede local." -ForegroundColor DarkGray


exit 0
