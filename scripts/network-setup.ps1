param(
    [switch]$SkipFirewall,
    [switch]$AllowPublic,
    [string]$Ip = ""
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
$ip = $Ip
if (-not $ip) {
    try {
        $cfg = Get-NetIPConfiguration | Where-Object {
            $_.IPv4DefaultGateway -ne $null -and $_.IPv4Address.IPAddress -notlike "169.254.*"
        } | Select-Object -First 1
        if ($cfg) { $ip = @($cfg.IPv4Address)[0].IPAddress }
    } catch {
        $ip = $null
    }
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
    Write-Host "Nao consegui detectar o IP da rede. Use -Ip 192.168.x.x ou confira o Wi-Fi/cabo." -ForegroundColor Red
    exit 1
}
$parsed = $null
if (-not [System.Net.IPAddress]::TryParse($ip, [ref]$parsed)) {
    Write-Host "IP invalido: $ip" -ForegroundColor Red
    exit 1
}
Write-Host "IP detectado: $ip" -ForegroundColor Cyan

# ------------------------------------------------------------- perfil de rede
$networkCategory = "Public"
try {
    $conn = Get-NetConnectionProfile | Where-Object { $_.IPv4Connectivity -eq "Internet" } |
        Select-Object -First 1
    if ($conn) { $networkCategory = $conn.NetworkCategory.ToString() }
} catch {
    $networkCategory = "Public"
}
$firewallProfile = switch ($networkCategory) {
    "Private" { "Private" }
    "DomainAuthenticated" { "Domain" }
    default { "Public" }
}
Write-Host "Perfil de rede: $networkCategory (firewall: $firewallProfile)" -ForegroundColor DarkCyan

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

Write-Host "Gerando certificado para $ip (e miko.local opcional)..." -ForegroundColor Cyan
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
$ip | Set-Content -Path (Join-Path $certDir "cert-ip.txt") -Encoding ascii

# QR opcional (segno)
& $python -m pip install -r requirements-network.txt --quiet
if ($LASTEXITCODE -ne 0) {
    Write-Host "Aviso: nao consegui instalar o segno (QR). O codigo de 6 digitos continua funcionando." -ForegroundColor Yellow
}

# --------------------------------------------------------------- configuracao
& $python -c "from app.config import Settings; s=Settings.load(); s.save_network(enabled=True, https=True, certfile='data/certs/miko.pem', keyfile='data/certs/miko-key.pem', hostname='miko.local'); print('config ok')"
if ($LASTEXITCODE -ne 0) {
    Write-Host "Nao consegui salvar a configuracao." -ForegroundColor Red
    exit 1
}
$port = (& $python -c "from app.config import Settings; print(Settings.load().port)").Trim()
if (-not $port) { $port = "8780" }

# ------------------------------------------------------------------ firewall
$firewallStatus = "nao alterado"
if (-not $SkipFirewall) {
    $targetProfile = $firewallProfile
    $shouldConfigure = $true
    if ($firewallProfile -eq "Public" -and -not $AllowPublic) {
        $shouldConfigure = $false
        $firewallStatus = "nao configurado (rede Publica)"
        Write-Host "Rede Publica detectada. Por seguranca, a regra nao sera criada automaticamente." -ForegroundColor Yellow
        Write-Host "Recomendo mudar a rede para Privada nas configuracoes do Windows." -ForegroundColor Yellow
    }
    if ($shouldConfigure) {
        $isAdmin = ([Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
            [Security.Principal.WindowsBuiltInRole]::Administrator
        )
        if ($isAdmin) {
            Remove-NetFirewallRule -DisplayName "Miko (LAN)" -ErrorAction SilentlyContinue
            Remove-NetFirewallRule -DisplayName "Miko mDNS" -ErrorAction SilentlyContinue
            New-NetFirewallRule -DisplayName "Miko (LAN)" -Direction Inbound -Action Allow `
                -Protocol TCP -LocalPort $port -Profile $targetProfile | Out-Null
            New-NetFirewallRule -DisplayName "Miko mDNS" -Direction Inbound -Action Allow `
                -Protocol UDP -LocalPort 5353 -Profile $targetProfile | Out-Null
            $firewallStatus = "liberado no perfil $targetProfile"
            Write-Host "Firewall liberado no perfil $targetProfile (TCP $port + UDP 5353)." -ForegroundColor Green
        } else {
            $firewallStatus = "pendente (precisa de admin)"
            Write-Host "Firewall nao alterado (precisa de admin). Rode no PowerShell admin:" -ForegroundColor Yellow
            Write-Host "  New-NetFirewallRule -DisplayName ""Miko (LAN)"" -Direction Inbound -Action Allow -Protocol TCP -LocalPort $port -Profile $targetProfile" -ForegroundColor DarkGray
            Write-Host "  New-NetFirewallRule -DisplayName ""Miko mDNS"" -Direction Inbound -Action Allow -Protocol UDP -LocalPort 5353 -Profile $targetProfile" -ForegroundColor DarkGray
        }
    } else {
        Write-Host "Se aceitar o risco em rede Publica, rode como admin:" -ForegroundColor Yellow
        Write-Host "  New-NetFirewallRule -DisplayName ""Miko (LAN)"" -Direction Inbound -Action Allow -Protocol TCP -LocalPort $port -Profile Public" -ForegroundColor DarkGray
        Write-Host "  New-NetFirewallRule -DisplayName ""Miko mDNS"" -Direction Inbound -Action Allow -Protocol UDP -LocalPort 5353 -Profile Public" -ForegroundColor DarkGray
        Write-Host "Ou rode este script com -AllowPublic." -ForegroundColor DarkGray
    }
}

Write-Host ""
Write-Host "Rede local configurada." -ForegroundColor Green
Write-Host "Perfil de rede: $networkCategory | Firewall: $firewallStatus" -ForegroundColor DarkCyan
Write-Host "No PC:              https://127.0.0.1:$port"
Write-Host "No celular (estavel): https://miko.local:$port"
Write-Host "Fallback pelo IP:    https://${ip}:$port"
Write-Host ""
Write-Host "1) Instale data\certs\rootCA.pem no celular (uma vez):" -ForegroundColor Cyan
Write-Host "   Android: Configuracoes > Seguranca > Criptografia e credenciais > Instalar certificado > CA"
Write-Host "   iPhone:  envie/baixe o rootCA.pem, instale o perfil e ative em"
Write-Host "            Ajustes > Geral > Sobre > Confianca em certificados"
Write-Host "2) Reinicie o servidor: scripts\stop.ps1 ; scripts\start-background.ps1"
Write-Host "3) Abra https://miko.local:$port no celular e gere o codigo em Configuracoes > Rede local."
Write-Host "   Se o celular nao resolver miko.local, use o fallback https://${ip}:$port."
Write-Host ""
Write-Host "Dica: rode scripts\serve-ca.ps1 para baixar a CA pelo celular na rede local." -ForegroundColor DarkGray
Write-Host "O mDNS anuncia miko.local automaticamente; o certificado tambem e renovado por IP no startup." -ForegroundColor DarkGray

exit 0
