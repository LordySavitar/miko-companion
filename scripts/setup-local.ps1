param(
    [ValidateSet("leve", "qualidade")]
    [string]$Profile = "leve",
    [string]$Only = "",
    [switch]$DryRun,
    [switch]$Remove,
    [switch]$Yes,
    [switch]$SkipOllama,
    [switch]$InstallOllama
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch { }

function Step($text) { Write-Output ("[miko] " + $text) }
function Warn($text) { Write-Output ("[aviso] " + $text) }
function Fail($text) { Write-Output ("[erro] " + $text); exit 1 }

function Invoke-Native {
    param($File, [string[]]$Arguments)
    $script:NativeExit = 0
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & $File @Arguments 2>&1 | ForEach-Object { Write-Output $_ }
        $script:NativeExit = $LASTEXITCODE
    } catch {
        $script:NativeExit = 1
        Warn ("falha ao executar " + $File + ": " + $_)
    } finally {
        $ErrorActionPreference = $previous
    }
}

function Save-File {
    param([string]$Url, [string]$Destination)
    $previous = $ErrorActionPreference
    $previousProgress = $ProgressPreference
    $ErrorActionPreference = "Continue"
    $ProgressPreference = "SilentlyContinue"
    $ok = $false
    try {
        Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $Destination -TimeoutSec 600
        $ok = $true
    } catch {
        Warn ("download falhou: " + $Url + " - " + $_.Exception.Message)
    } finally {
        $ErrorActionPreference = $previous
        $ProgressPreference = $previousProgress
    }
    return $ok
}

$manifestPath = Join-Path $root "config\local-models.json"
if (-not (Test-Path $manifestPath)) { Fail "manifesto nao encontrado: $manifestPath" }
$manifest = Get-Content $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json

$profileInfo = $manifest.profiles.$Profile
if (-not $profileInfo) { Fail "perfil invalido: $Profile" }

$items = @()
foreach ($itemId in $profileInfo.items) {
    $item = $manifest.items.$itemId
    if (-not $item) { Fail "item inexistente no manifesto: $itemId" }
    $item | Add-Member -NotePropertyName id -NotePropertyValue $itemId -Force
    $items += $item
}

if ($Only) {
    $filters = @()
    foreach ($part in $Only.Split(",")) {
        $value = $part.Trim().ToLower()
        if ($value -eq "chat") { $filters += "ollama" }
        elseif ($value -eq "stt") { $filters += "whisper" }
        elseif ($value -eq "embeddings") { $filters += "fastembed" }
        elseif ($value -eq "tts") { $filters += "piper" }
        elseif ($value -eq "vision") { $filters += "vision-moondream" }
        elseif ($value -in @("vision-qwen", "vision-qwen35", "qwen", "vision-quality")) { $filters += "vision-qwen35" }
        elseif ($value -eq "vision-all") {
            $filters += "vision-moondream"
            $filters += "vision-qwen35"
        }
        elseif ($value) { $filters += $value }
    }
    foreach ($extraId in $manifest.extras) {
        if ($filters -contains $extraId) {
            $extra = $manifest.items.$extraId
            if ($extra) {
                $extra | Add-Member -NotePropertyName id -NotePropertyValue $extraId -Force
                $items += $extra
            }
        }
    }
    $items = @($items | Where-Object { ($filters -contains $_.kind) -or ($filters -contains $_.id) })
}

$totalGb = 0.0
foreach ($item in $items) { $totalGb += [double]$item.size_gb }
Step ("perfil=" + $Profile + " itens=" + $items.Count + " tamanho~" + [math]::Round($totalGb, 2) + "GB")

if ($DryRun) {
    foreach ($item in $items) {
        Step ("plano: " + $item.kind + " " + $item.model + " ~" + $item.size_gb + "GB")
    }
    exit 0
}

# ------------------------------------------------------------------ Ollama
function Find-Ollama {
    $command = Get-Command ollama -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    if ($env:LOCALAPPDATA) {
        $candidate = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
        if (Test-Path $candidate) { return $candidate }
    }
    return $null
}

function Find-Winget {
    $command = Get-Command winget -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    if ($env:LOCALAPPDATA) {
        $candidate = Join-Path $env:LOCALAPPDATA "Microsoft\WindowsApps\winget.exe"
        if (Test-Path $candidate) { return $candidate }
    }
    return $null
}

function Test-Ollama {
    try {
        Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 2 | Out-Null
        return $true
    } catch { return $false }
}

$chatItems = @($items | Where-Object { $_.kind -eq "ollama" })

if ($Remove) {
    $exe = Find-Ollama
    if ($exe) {
        foreach ($item in $chatItems) {
            Step ("removendo modelo " + $item.model)
            Invoke-Native $exe @("rm", $item.model)
        }
    }
    $cache = Join-Path $root "data\models\fastembed"
    if (Test-Path $cache) {
        Remove-Item -Recurse -Force $cache -ErrorAction SilentlyContinue
        Step "cache de embeddings removido"
    }
    $piper = Join-Path $root "vendor\piper"
    if (Test-Path $piper) {
        Remove-Item -Recurse -Force $piper -ErrorAction SilentlyContinue
        Step "Piper removido"
    }
    $piperVoices = Join-Path $root "data\models\piper"
    if (Test-Path $piperVoices) {
        Remove-Item -Recurse -Force $piperVoices -ErrorAction SilentlyContinue
        Step "voz offline removida"
    }
    Step "espaco liberado (a voz do faster-whisper e compartilhada e foi mantida)"
    exit 0
}

$drive = (Get-Item $root).PSDrive
if ($drive -and $drive.Free -lt ($totalGb * 1.5 * 1GB)) {
    $freeGb = [math]::Round($drive.Free / 1GB, 1)
    Fail ("espaco insuficiente: livre " + $freeGb + "GB, necessario ~" + [math]::Round($totalGb * 1.5, 1) + "GB")
}

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { Fail "ambiente .venv nao encontrado; rode scripts\setup.ps1 antes" }

$ollama = Find-Ollama
$needChat = $chatItems.Count -gt 0

if ($needChat -and -not $ollama) {
    if (-not $SkipOllama -and -not $InstallOllama -and -not $Yes) {
        $answer = Read-Host "O Ollama nao foi encontrado. Instalar agora via winget? [s/N]"
        if ($answer -match '^[sS]') { $InstallOllama = $true }
    }
    if ($InstallOllama) {
        $winget = Find-Winget
        if ($winget) {
            Step "instalando Ollama via winget..."
            Invoke-Native $winget @(
                "install", "--id", "Ollama.Ollama", "--exact", "--silent",
                "--accept-source-agreements", "--accept-package-agreements"
            )
            Start-Sleep -Seconds 2
            $ollama = Find-Ollama
        } else {
            Warn "winget nao encontrado. Instale manualmente: https://ollama.com/download"
        }
    } else {
        Warn "chat local ignorado: instale o Ollama em https://ollama.com/download"
    }
}

if ($needChat -and $ollama) {
    if (-not (Test-Ollama)) {
        Step "iniciando o Ollama em segundo plano..."
        Start-Process -FilePath $ollama -ArgumentList "serve" -WindowStyle Hidden
        $ok = $false
        for ($i = 0; $i -lt 30; $i++) {
            Start-Sleep -Seconds 1
            if (Test-Ollama) { $ok = $true; break }
        }
        if (-not $ok) { Warn "o Ollama nao respondeu em 30s; continuando o restante" }
    }
    foreach ($item in $chatItems) {
        if (-not (Test-Ollama)) { break }
        Step ("baixando " + $item.model + " (pode levar alguns minutos)")
        Invoke-Native $ollama @("pull", $item.model)
        if ($script:NativeExit -ne 0) { Warn ("falha ao baixar " + $item.model) }
    }
}

# --------------------------------------------------------------------- STT
$sttItem = $items | Where-Object { $_.kind -eq "whisper" } | Select-Object -First 1
if ($sttItem) {
    Step ("preparando voz para texto (" + $sttItem.model + " int8)")
    $env:MIKO_STT_MODEL = $sttItem.model
    $sttCode = @'
import os
from faster_whisper import WhisperModel
model = os.environ["MIKO_STT_MODEL"]
WhisperModel(model, device="cpu", compute_type="int8")
print("stt pronto")
'@
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    $sttCode | & $python -
    $sttExit = $LASTEXITCODE
    $ErrorActionPreference = $previous
    if ($sttExit -ne 0) {
        Warn "faster-whisper indisponivel; instale com scripts\setup.ps1 -STT"
    }
}

# -------------------------------------------------------------- embeddings
$embItem = $items | Where-Object { $_.kind -eq "fastembed" } | Select-Object -First 1
if ($embItem) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & $python -c "import fastembed" *> $null
    $hasFastembed = ($LASTEXITCODE -eq 0)
    $ErrorActionPreference = $previous
    if (-not $hasFastembed) {
        Step "instalando fastembed..."
        Invoke-Native $python @("-m", "pip", "install", "fastembed>=0.7", "--quiet")
    }
    Step ("baixando embeddings (" + $embItem.model + ")")
    $env:MIKO_EMB_MODEL = $embItem.model
    $env:MIKO_EMB_CACHE = Join-Path $root "data\models\fastembed"
    $embCode = @'
import os
from pathlib import Path
cache = Path(os.environ["MIKO_EMB_CACHE"])
cache.mkdir(parents=True, exist_ok=True)
name = os.environ["MIKO_EMB_MODEL"]
from fastembed import TextEmbedding
try:
    TextEmbedding(model_name=name, cache_dir=str(cache))
except Exception:
    from fastembed.common.model_description import ModelSource, PoolingType
    TextEmbedding.add_custom_model(
        model=name,
        pooling=PoolingType.MEAN,
        normalization=True,
        sources=ModelSource(hf=name),
        dim=384,
        model_file="onnx/model.onnx",
    )
    TextEmbedding(model_name=name, cache_dir=str(cache))
print("embeddings prontos")
'@
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    $embCode | & $python -
    $embExit = $LASTEXITCODE
    $ErrorActionPreference = $previous
    if ($embExit -ne 0) { Warn "falha ao baixar embeddings; a busca continua usando FTS5" }
}

# ------------------------------------------------------------------- Piper
$piperItem = $items | Where-Object { $_.kind -eq "piper" } | Select-Object -First 1
if ($piperItem) {
    $piperDir = Join-Path $root "vendor\piper"
    $voiceDir = Join-Path $root "data\models\piper"
    New-Item -ItemType Directory -Force $piperDir | Out-Null
    New-Item -ItemType Directory -Force $voiceDir | Out-Null
    $isWindows = ($env:OS -eq "Windows_NT")
    $exeName = if ($isWindows) { "piper.exe" } else { "piper" }
    $exePath = Join-Path $piperDir $exeName

    if ($piperItem.package) {
        $wanted = $null
        if ($piperItem.package -match "==") {
            $wanted = ($piperItem.package -split "==")[1].Trim()
        }
        $current = $null
        $previous = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        if ($wanted) {
            $current = (& $python -c "import importlib.metadata as m; print(m.version('piper-tts'))" 2>$null)
        } else {
            & $python -c "import piper" *> $null
            if ($LASTEXITCODE -eq 0) { $current = "ok" }
        }
        $ErrorActionPreference = $previous
        $needsPiper = (-not $current) -or ($wanted -and $current.ToString().Trim() -ne $wanted)
        if ($needsPiper) {
            Step "instalando Piper ($($piperItem.package))..."
            Invoke-Native $python @("-m", "pip", "install", $piperItem.package, "--quiet")
        }
        $candidate = Join-Path $root ".venv\Scripts\piper.exe"
        if (Test-Path $candidate) { $exePath = $candidate }
        if (-not $isWindows) {
            $candidate = Join-Path $root ".venv/bin/piper"
            if (Test-Path $candidate) { $exePath = $candidate }
        }
    }

    if (-not (Test-Path $exePath) -and $isWindows) {
        $url = $piperItem.binary_url.windows
        if ($url) {
            $zip = Join-Path $env:TEMP ("miko-piper-" + [guid]::NewGuid().ToString() + ".zip")
            Step "baixando Piper (binario oficial)..."
            if (Save-File $url $zip) {
                try {
                    Expand-Archive -Path $zip -DestinationPath (Join-Path $root "vendor") -Force
                } catch {
                    Warn ("nao consegui extrair o Piper: " + $_)
                }
                Remove-Item $zip -Force -ErrorAction SilentlyContinue
            }
        }
    }

    $onnx = Join-Path $voiceDir ($piperItem.model + ".onnx")
    $json = Join-Path $voiceDir ($piperItem.model + ".onnx.json")
    if (-not (Test-Path $onnx)) {
        Step ("baixando voz offline (" + $piperItem.model + ")")
        Save-File $piperItem.voice_url $onnx | Out-Null
    }
    if (-not (Test-Path $json)) {
        Save-File $piperItem.voice_json_url $json | Out-Null
    }

    if ((Test-Path $onnx) -and $piperItem.sha256) {
        $hash = (Get-FileHash $onnx -Algorithm SHA256).Hash.ToLower()
        if ($hash -ne $piperItem.sha256) {
            Warn "hash da voz diferente do manifesto (pode ter sido atualizada)"
        } else {
            Step "voz offline verificada"
        }
    }

    if (-not (Test-Path $exePath)) {
        $found = Get-ChildItem -Path (Join-Path $root "vendor") -Filter $exeName -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($found) { $exePath = $found.FullName }
    }

    if ((Test-Path $onnx) -and (Test-Path $json)) {
        $probeScript = Join-Path $env:TEMP ("miko-piper-probe-" + [guid]::NewGuid().ToString() + ".py")
        @'
from app.config import Settings
from app.tts import TTS

result = TTS(Settings())._piper_synth("Ola, eu sou a Miko.")
raise SystemExit(0 if result and len(result[0]) > 1000 else 1)
'@ | Set-Content -Path $probeScript -Encoding utf8
        $previous = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        try {
            & $python $probeScript *> $null
            $probeOk = ($LASTEXITCODE -eq 0)
        } finally {
            $ErrorActionPreference = $previous
            Remove-Item $probeScript -Force -ErrorAction SilentlyContinue
        }
        if ($probeOk) {
            Step "voz offline pronta"
        } else {
            Warn "Piper instalado, mas o teste de voz falhou"
        }
    } else {
        Warn "voz offline incompleta; confira vendor\piper e data\models\piper"
    }
}

Step "concluido"
if ($needChat -and -not (Find-Ollama)) {
    Warn "o chat local ainda depende do Ollama: https://ollama.com/download"
}
exit 0
