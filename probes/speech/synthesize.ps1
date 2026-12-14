$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$scriptLines = Get-Content -Raw "$PSScriptRoot/script.json" | ConvertFrom-Json
$format = [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(16000, 'Sixteen', 'Mono')
$speaker = [System.Speech.Synthesis.SpeechSynthesizer]::new()
try {
    foreach ($voice in 'David', 'Zira') {
        $speaker.SelectVoice("Microsoft $voice Desktop")
        $folder = New-Item -Force -ItemType Directory ".speech/$voice"
        for ($i = 0; $i -lt $scriptLines.Count; $i++) {
            $speaker.SetOutputToWaveFile("$($folder.FullName)/$i.wav", $format)
            $speaker.Speak($scriptLines[$i].say)
            $speaker.SetOutputToNull()
        }
    }
} finally {
    $speaker.Dispose()
}
