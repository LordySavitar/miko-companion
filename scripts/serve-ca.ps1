param([int]$Port = 8781)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$ca = Join-Path $root "data\certs\rootCA.pem"
if (-not (Test-Path $ca)) {
    Write-Host "rootCA.pem nao encontrado. Rode scripts\network-setup.ps1 primeiro." -ForegroundColor Red
    exit 1
}

$share = Join-Path $env:TEMP "miko-ca-share"
New-Item -ItemType Directory -Force $share | Out-Null
Copy-Item $ca (Join-Path $share "rootCA.pem") -Force
@'
<!doctype html>
<html lang="pt-BR"><meta charset="utf-8"><title>Certificado da Miko</title>
<body style="font:16px system-ui;background:#0b0712;color:#ece8f6;padding:24px;max-width:640px">
<h1>Certificado local da Miko</h1>
<p>Baixe o arquivo e instale como certificado de CA no aparelho.</p>
<p><a style="color:#c084fc" href="rootCA.pem">Baixar rootCA.pem</a></p>
<p><b>Android:</b> Configuracoes &gt; Seguranca &gt; Criptografia e credenciais &gt;
Instalar certificado &gt; Certificado de CA.</p>
<p><b>iPhone:</b> baixe, instale o perfil e ative em Ajustes &gt; Geral &gt; Sobre &gt;
Confianca em certificados.</p>
</body></html>
'@ | Set-Content -Path (Join-Path $share "index.html") -Encoding utf8

$ip = $null
try {
    $cfg = Get-NetIPConfiguration | Where-Object {
        $_.IPv4DefaultGateway -ne $null -and $_.IPv4Address.IPAddress -notlike "169.254.*"
    } | Select-Object -First 1
    if ($cfg) { $ip = @($cfg.IPv4Address)[0].IPAddress }
} catch { $ip = $null }

$python = Join-Path $root ".venv\Scripts\python.exe"
Write-Host "Servindo a CA em http://${ip}:$Port/" -ForegroundColor Cyan
Write-Host "Pare com Ctrl+C quando terminar." -ForegroundColor DarkGray
& $python -m http.server $Port --bind 0.0.0.0 --directory $share
