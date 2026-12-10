param([switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$adb = if ($env:DOTPULSE_ADB) { $env:DOTPULSE_ADB } else { Join-Path $env:LOCALAPPDATA 'Arduino15\packages\arduino\tools\adb\32.0.0\adb.exe' }
$serial = if ($env:DOTPULSE_SERIAL) { $env:DOTPULSE_SERIAL } else { '737798171' }
$base = 'http://127.0.0.1:8770'
if (!(Test-Path -LiteralPath $adb -PathType Leaf)) { throw 'ADB not found. Set DOTPULSE_ADB to the installed Arduino adb.exe.' }
if (((& $adb -s $serial get-state 2>$null) -join '').Trim() -ne 'device') { throw "UNO Q $serial not connected over ADB USB." }
$inspection=$null
try {
    $raw=(& $adb -s $serial shell 'docker inspect dotpulse-avatar' 2>$null) -join "`n"
    if ($LASTEXITCODE -eq 0 -and $raw) { $inspection=@($raw | ConvertFrom-Json)[0] }
} catch {}
if (!$inspection) {
    & $adb -s $serial shell 'test -f /home/arduino/ArduinoApps/dotpulse-avatar/ops/run_board.sh && sh /home/arduino/ArduinoApps/dotpulse-avatar/ops/run_board.sh'
    if ($LASTEXITCODE -ne 0) { throw 'DotPulse board deployment is not installed. See README.' }
} elseif ($inspection.Config.Labels.'org.dotpulse.project' -eq 'dotpulse-avatar' -and !$inspection.State.Running) {
    & $adb -s $serial shell 'docker start dotpulse-avatar' | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Could not start the project container.' }
} elseif ($inspection.Config.Labels.'org.dotpulse.project' -ne 'dotpulse-avatar') {
    throw 'Container name collision; will not use or stop another container.'
}
$listener = Get-NetTCPConnection -State Listen -LocalPort 8770 -ErrorAction SilentlyContinue | Select-Object -First 1
$ready = $false
function Test-OwnListener {
    try {
        $reply = Invoke-RestMethod -TimeoutSec 2 -Uri "$base/api/health"
        return $reply.ok -and $reply.service -eq 'DotPulse'
    } catch { return $false }
}
if ($listener) {
    if ($listener.LocalAddress -ne '127.0.0.1' -or !(Test-OwnListener)) { throw 'Port 8770 already belongs to another listener; nothing stopped.' }
    $ready = $true
} else {
    $python = (Get-Command python.exe -ErrorAction Stop).Source
    $run = Join-Path $root '.runtime'
    [IO.Directory]::CreateDirectory($run)|Out-Null
    $env:DOTPULSE_ADB=$adb
    $env:DOTPULSE_SERIAL=$serial
    $server = Join-Path $root 'pc\server.py'
    $proc = Start-Process -FilePath $python -ArgumentList @('-B',('"' + $server + '"')) -WorkingDirectory $root -WindowStyle Hidden -RedirectStandardOutput (Join-Path $run 'dashboard.stdout.log') -RedirectStandardError (Join-Path $run 'dashboard.stderr.log') -PassThru
    for ($i=0; $i -lt 35; $i++) {
        if (Test-OwnListener) { $ready=$true; break }
        if ($proc.HasExited) { break }
        Start-Sleep -Milliseconds 250
    }
}
if (!$ready) { throw 'Dashboard did not start. See .runtime/dashboard.stderr.log.' }
if (!$NoBrowser) { Start-Process $base }
Write-Output "DotPulse ready on $base"
