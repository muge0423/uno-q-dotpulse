param([switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$run = Join-Path $root '.runtime'
[IO.Directory]::CreateDirectory($run) | Out-Null
trap {
    $failure = $_
    if ($run) {
        Add-Content -LiteralPath (Join-Path $run 'launcher.log') -Encoding UTF8 -ErrorAction SilentlyContinue -Value "$(Get-Date -Format s) $($failure.Exception.Message)"
    }
    break
}
$adb = if ($env:DOTPULSE_ADB) { $env:DOTPULSE_ADB } else { Join-Path $env:LOCALAPPDATA 'Arduino15\packages\arduino\tools\adb\32.0.0\adb.exe' }
$serial = if ($env:DOTPULSE_SERIAL) { $env:DOTPULSE_SERIAL } else { '737798171' }
$base = 'http://127.0.0.1:8770'
if (!(Test-Path -LiteralPath $adb -PathType Leaf)) { throw 'ADB not found. Set DOTPULSE_ADB to the installed Arduino adb.exe.' }
# Windows PowerShell 5.1 can turn ADB's normal daemon startup message on
# stderr into a terminating error. Keep native output separate from exit status.
function Test-DotPulseUsb {
    $ErrorActionPreference = 'Continue'
    $state = (& $adb -s $serial get-state 2>$null) -join ''
    return ($LASTEXITCODE -eq 0 -and $state.Trim() -eq 'device')
}
for ($i=0; $i -lt 10; $i++) {
    if (Test-DotPulseUsb) { break }
    Start-Sleep -Milliseconds 500
}
if ($i -eq 10) { throw "UNO Q $serial not connected. Check the USB data cable and 'adb devices -l'." }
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
        return $reply.ok -and $reply.service -eq 'DotPulse' -and $reply.version -eq 3
    } catch { return $false }
}
if ($listener) {
    if ($listener.LocalAddress -ne '127.0.0.1' -or !(Test-OwnListener)) { throw 'Port 8770 already belongs to another listener; nothing stopped.' }
    $ready = $true
} else {
    $python = (Get-Command python.exe -ErrorAction Stop).Source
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

# /api/health only checks the Windows process. Require a real MCU frame.
function Wait-DotPulseFrame {
    $missing = 0
    for ($attempt=0; $attempt -lt 12; $attempt++) {
        try {
            $status = Invoke-RestMethod -TimeoutSec 4 -Uri "$base/api/status"
            if ($status.ok -and $status.connected -and $status.frame -cmatch '^[0-7]{104}$') {
                return $status
            }
            $reason = [string]$status.last_error
        } catch { $reason = $_.Exception.Message }
        if ($reason -match 'method dp_apply not available') { $missing++ } else { $missing=0 }
        if ($attempt -eq 0) { Write-Host 'Waiting for the UNO Q frame...' }
        Start-Sleep -Milliseconds 500
    }
    if ($missing -ge 3) { return $null }
    throw "Dashboard is running but the UNO Q frame is unavailable. $reason"
}

function Restore-DotPulseBridge {
    # Only the verified DotPulse sketch is eligible. Read the running board,
    # not the build directory. Never erase or program flash during startup.
    $expected = 'fee07de92393d10155daba56dbf39b6a4e8c0f16381cd1dbec3d479ce66b87e7'
    $ocd = '/opt/openocd/bin/openocd -d1 -s /opt/openocd -f openocd_gpiod.cfg'
    $ports = 'gdb port disabled; telnet port disabled; tcl port disabled'
    Write-Host 'DotPulse MCU methods unavailable. Checking installed firmware...'
    $hash = (& $adb -s $serial shell "$ocd -c '$ports; init; dump_image /dev/stdout 0x08100000 84372; shutdown' | sha256sum") -join ''
    if ($LASTEXITCODE -ne 0 -or $hash -notmatch "^$expected\s+-\s*$") {
        throw 'Cannot verify the installed DotPulse sketch. MCU left unchanged.'
    }
    $rawApps = (& $adb -s $serial shell 'arduino-app-cli app ps --format json') -join "`n"
    if ($LASTEXITCODE -ne 0) { throw 'Cannot check active Arduino apps. MCU left unchanged.' }
    $apps = $rawApps | ConvertFrom-Json
    if ($apps.PSObject.Properties.Name -notcontains 'apps' -or $apps.apps) {
        throw 'Arduino app active or unknown app state. MCU left unchanged.'
    }
    # The MCU can finish registering while the checksum is being read.
    $current = Invoke-RestMethod -TimeoutSec 4 -Uri "$base/api/status"
    if ($current.connected -or $current.last_error -notmatch 'method dp_apply not available') { return }
    Write-Host 'Resetting the verified DotPulse MCU once (no flash write)...'
    & $adb -s $serial shell "$ocd -c '$ports; reset_config srst_only srst_push_pull; init; reset; shutdown'" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'DotPulse MCU reset failed.' }
}

$status = Wait-DotPulseFrame
if (!$status) {
    Restore-DotPulseBridge
    $status = Wait-DotPulseFrame
    if (!$status) { throw 'DotPulse MCU still unavailable. Check the board and Arduino Router.' }
}
if (!$NoBrowser) { Start-Process $base }
Write-Output "DotPulse ready on $base (MCU seq $($status.seq), 104 pixels)"
