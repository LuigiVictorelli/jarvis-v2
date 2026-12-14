param([string]$SwitchAndSendLog, [ValidateSet('restored', 'covered', 'minimized')] [string]$Window = 'restored')

$ErrorActionPreference = 'Stop'
Add-Type -Path "$PSScriptRoot/Foreground.cs" -ReferencedAssemblies System.Windows.Forms
$rec = [Foreground]::new()
try {
    if ($SwitchAndSendLog) {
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
if ($SwitchAndSendLog -and $rec.Count) { throw 'Foreground event recorded' }
