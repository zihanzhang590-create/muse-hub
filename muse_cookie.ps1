$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime | Out-Null
$null = [Windows.Security.Cryptography.DataProtection.DataProtectionProvider, Windows.Security.Cryptography.DataProtection, ContentType = WindowsRuntime]
$null = [Windows.Security.Cryptography.CryptographicBuffer, Windows.Security.Cryptography, ContentType = WindowsRuntime]

$base = Join-Path $env:LOCALAPPDATA 'Packages\Facebook.Muse_8xx8rvfyw5nnt\LocalState\auth\muse.auth.tokens'
$file = Join-Path $base '72656E657765645F636F6F6B69655F73657373696F6E5F7631.bin'
$bytes = [IO.File]::ReadAllBytes($file)
$inbuf = [System.Runtime.InteropServices.WindowsRuntime.WindowsRuntimeBufferExtensions]::AsBuffer([byte[]]$bytes)
$provider = New-Object Windows.Security.Cryptography.DataProtection.DataProtectionProvider 'LOCAL=user'
$op = $provider.UnprotectAsync($inbuf)

$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
$task = $asTask.MakeGenericMethod([Windows.Storage.Streams.IBuffer]).Invoke($null, @($op))
$task.Wait() | Out-Null

$toArray = ([System.Runtime.InteropServices.WindowsRuntime.WindowsRuntimeBufferExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'ToArray' -and $_.GetParameters().Count -eq 1
} | Select-Object -First 1)
$arr = $toArray.Invoke($null, @($task.Result))

[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
[Console]::Write([Text.Encoding]::UTF8.GetString($arr))
