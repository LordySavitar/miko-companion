param(
    [switch]$STT,
    [switch]$Piper,
    [switch]$Alexa,
    [switch]$FireTV
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host ""
Write-Host "  Miko - instalacao" -ForegroundColor Magenta
Write-Host "  -----------------" -ForegroundColor DarkGray

$candidates = @(
    @{ exe = "py"; args = @("-3.13") },
    @{ exe = "py"; args = @("-3.12") },
    @{ exe = "py"; args = @("-3.11") },
    @{ exe = "python"; args = @() }
)

$chosen = $null
foreach ($candidate in $candidates) {
    if (-not (Get-Command $candidate.exe -ErrorAction SilentlyContinue)) { continue }
    & $candidate.exe @($candidate.args) -c "import sys; assert sys.version_info >= (3, 11)" 2>$null
    if ($LASTEXITCODE -eq 0) {
        $chosen = $candidate
        break
    }
}

if (-not $chosen) {
    Write-Host "Python 3.11+ nao encontrado. Instale em https://www.python.org/downloads/" -ForegroundColor Red
    exit 1
}

& $chosen.exe @($chosen.args) -m venv .venv

$python = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "Falha ao criar o ambiente virtual." -ForegroundColor Red
    exit 1
}

& $python -c "import sys; print('  Python', sys.version.split()[0])"

Write-Host "  instalando dependencias..." -ForegroundColor DarkGray
& $python -m pip install --upgrade pip --quiet
& $python -m pip install -r requirements.txt

if ($STT) {
    Write-Host "  instalando faster-whisper (STT local)..." -ForegroundColor DarkGray
    & $python -m pip install -r requirements-stt.txt
}

if ($Piper) {
    Write-Host "  instalando Piper (TTS offline)..." -ForegroundColor DarkGray
    & $python -m pip install -r requirements-piper.txt
}

if ($Alexa) {
    Write-Host "  instalando AlexaPy (integracao Echo/Alexa opcional)..." -ForegroundColor DarkGray
    & $python -m pip install -r requirements-alexa.txt
}

if ($FireTV) {
    Write-Host "  instalando adb-shell (controle local do Fire TV opcional)..." -ForegroundColor DarkGray
    & $python -m pip install -r requirements-firetv.txt
}

if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
    Write-Host "  .env criado: coloque sua OPENROUTER_API_KEY nele." -ForegroundColor Yellow
}

if (-not (Test-Path settings.json)) {
    Copy-Item config\settings.example.json settings.json
}

Write-Host ""
Write-Host "  Pronto. Inicie com:  .\scripts\start.ps1" -ForegroundColor Green
Write-Host "  (ou de dois cliques em start.bat)" -ForegroundColor DarkGray
Write-Host ""
