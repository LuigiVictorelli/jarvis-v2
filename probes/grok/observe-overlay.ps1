param(
    [Parameter(Mandatory)] [ValidateSet('front', 'partial', 'covered', 'maximized', 'minimized', 'secondary')] [string]$State,
    [Parameter(Mandatory)] [string]$Directory
)

$ErrorActionPreference = 'Stop'
Add-Type -Path @("$PSScriptRoot/Foreground.cs", "$PSScriptRoot/InputTarget.cs") -ReferencedAssemblies System.Windows.Forms,System.Drawing
$out = (New-Item -ItemType Directory -Path $Directory).FullName
$receiver = $null
$handle = 0
$stdout = [Console]::Out
$writer = [IO.StreamWriter]::new("$out/witness.log", $false, [Text.UTF8Encoding]::new($false))
$writer.AutoFlush = $true
try {
    if ($State -ne 'front') {
        $receiver = [InputTarget]::new($State)
        $handle = $receiver.Handle.ToInt64()
        Start-Sleep -Milliseconds 750
        if ([Foreground]::GetForegroundWindow().ToInt64() -ne $handle) {
            throw 'The input test app did not get focus during setup'
        }
    }
    [Console]::SetOut([IO.TextWriter]::Synchronized($writer))
    $rec = [Foreground]::new($true)
    try {
        uv run --locked python "$PSScriptRoot/record_overlay.py" --state $State --directory $out --receiver $handle --witness $PID |
            Set-Content -LiteralPath "$out/runs.log" -Encoding UTF8
        $result = $LASTEXITCODE
    } finally {
        $rec.Dispose()
    }
} finally {
    [Console]::SetOut($stdout)
    $writer.Dispose()
    if ($receiver) { $receiver.Dispose() }
}
if ($result -or $rec.Count -or $rec.FocusCount) {
    throw "Exchange failed. Inspect $out before starting another recording."
}
uv run --locked python "$PSScriptRoot/overlay_check.py" $out --state $State
if ($LASTEXITCODE) { throw "Incomplete overlay evidence in $out" }
