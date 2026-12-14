Add-Type -Path "$PSScriptRoot/Foreground.cs" -ReferencedAssemblies System.Windows.Forms
$rec = [Foreground]::new()
try { Start-Sleep -Seconds 75 } finally { $rec.Dispose() }
