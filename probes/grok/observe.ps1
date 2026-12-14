param(
    [string]$SwitchAndSendLog,
    [ValidateSet('restored', 'covered', 'minimized')] [string]$Window = 'restored',
    [string]$ReplyDirectory
)

$ErrorActionPreference = 'Stop'
Add-Type -Path "$PSScriptRoot/Foreground.cs" -ReferencedAssemblies System.Windows.Forms
$rec = [Foreground]::new()
try {
    if ($ReplyDirectory) {
        if ($SwitchAndSendLog) { throw 'Choose one series' }
        $directory = New-Item -ItemType Directory -Path $ReplyDirectory
        uv run --locked python "$PSScriptRoot/replies.py" --audio-log "$directory/audio.log" |
            Set-Content -LiteralPath "$directory/runs.log" -Encoding UTF8
        if ($LASTEXITCODE) { throw "Reply probe exited with $LASTEXITCODE" }
    } elseif ($SwitchAndSendLog) {
        if (Test-Path -LiteralPath $SwitchAndSendLog) { throw 'Choose a new log path' }
        uv run --locked python "$PSScriptRoot/send.py" --switch-and-send --window $Window |
            Set-Content -LiteralPath $SwitchAndSendLog -Encoding UTF8
        if ($LASTEXITCODE) { throw "Sender exited with $LASTEXITCODE" }
    } else {
        Start-Sleep -Seconds 75
    }
} finally {
    $rec.Dispose()
}
if (($SwitchAndSendLog -or $ReplyDirectory) -and $rec.Count) { throw 'Foreground event recorded' }
