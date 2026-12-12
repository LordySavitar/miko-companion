param(
    [switch]$ListVoices,
    [string]$TextFile = "",
    [string]$OutputFile = "",
    [string]$Voice = "",
    [string]$Pitch = "0%",
    [string]$Rate = "0%"
)

$ErrorActionPreference = "Stop"

try {
    Add-Type -AssemblyName System.Speech
    $synth = New-Object System.Speech.Synthesis.SpeechSynthesizer

    $voices = @(
        $synth.GetInstalledVoices() |
            Where-Object { $_.Enabled } |
            ForEach-Object {
                $info = $_.VoiceInfo
                [pscustomobject]@{
                    name    = $info.Name
                    culture = $info.Culture.Name
                    gender  = [string]$info.Gender
                }
            }
    )

    if ($ListVoices) {
        $voices | ConvertTo-Json -Compress
        $synth.Dispose()
        exit 0
    }

    if (-not $TextFile -or -not $OutputFile) {
        throw "TextFile e OutputFile sao obrigatorios"
    }
    if ($Pitch -notmatch '^[+-]?[0-9]{1,2}%$') { $Pitch = "0%" }
    if ($Rate -notmatch '^[+-]?[0-9]{1,2}%$') { $Rate = "0%" }

    $selected = $null
    if ($Voice) {
        $selected = $voices | Where-Object { $_.name -eq $Voice } | Select-Object -First 1
    }
    if (-not $selected) {
        $selected = $voices | Where-Object { $_.culture -eq "pt-BR" } | Select-Object -First 1
    }
    if (-not $selected) {
        throw "Nenhuma voz pt-BR instalada no Windows"
    }

    $synth.SelectVoice($selected.name)
    $text = [IO.File]::ReadAllText($TextFile, [Text.Encoding]::UTF8)
    $escaped = [System.Security.SecurityElement]::Escape($text)
    $ssml = "<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='pt-BR'><prosody pitch='$Pitch' rate='$Rate'>$escaped</prosody></speak>"

    if (Test-Path $OutputFile) {
        Remove-Item $OutputFile -Force
    }
    $synth.SetOutputToWaveFile($OutputFile)
    $synth.SpeakSsml($ssml)
    $synth.Dispose()
    exit 0
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
}
