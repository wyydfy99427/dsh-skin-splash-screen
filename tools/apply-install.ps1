# apply-install.ps1 - detached installer wrapper.
#
# Why this exists: installing must kill the app, and the agent usually runs
# inside that app, so killing it kills the agent. The real install therefore
# runs here and is launched by a scheduled task, which survives the parent.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\apply-install.ps1 -Mode relaunch
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\apply-install.ps1 -Mode shutdown -SettleSeconds 15
#
# settle -> close the app -> retry the swap until the handle is free (never poll
# Get-Process, that hangs) -> verify SHA256 -> relaunch or shut down.
# Every step is appended to build\install-log.txt.
#
# ASCII only: Windows PowerShell 5.1 reads BOM-less UTF-8 as ANSI.

[CmdletBinding()]
param(
    # relaunch = start the app again; shutdown = power off (for "I'll check tomorrow")
    [ValidateSet('relaunch', 'shutdown')]
    [string]$Mode = 'relaunch',
    # give the agent time to finish its last message before we kill anything
    [int]$SettleSeconds = 15,
    [int]$ShutdownDelaySeconds = 30,
    [string]$Live = '',
    [string]$AppName = ''
)

$ErrorActionPreference = 'Continue'
. (Join-Path $PSScriptRoot '_app.ps1')

$root  = Split-Path -Parent $PSScriptRoot
$stage = Join-Path $root 'build\app.asar'
$log   = Join-Path $root 'build\install-log.txt'

$live    = if ($Live)    { $Live }    else { Resolve-LiveAsar }
$appName = if ($AppName) { $AppName } else { Resolve-AppName $live }
$liveDir = Split-Path -Parent $live
$tmp     = Join-Path $liveDir 'app.asar.bootanim.tmp'
$exe     = Resolve-AppExe $live

function W([string]$m) {
    $line = ('{0}  {1}' -f (Get-Date).ToString('HH:mm:ss'), $m)
    Write-Output $line
    try { Add-Content -LiteralPath $log -Value $line -Encoding UTF8 } catch { }
}

W ('install start (mode={0})' -f $Mode)
W ("live  $live")
W ("exe   $exe")
W ("staged $stage")

if (-not (Test-Path -LiteralPath $stage)) {
    W 'ABORT: staged archive missing (run build_boot_page.py + repack_asar.py)'
    exit 1
}

W ("settling {0} s so the agent can finish its message ..." -f $SettleSeconds)
Start-Sleep -Seconds $SettleSeconds

$procs = @(Get-Process -Name $appName -ErrorAction SilentlyContinue)
W ('closing {0} process(es)' -f $procs.Count)
foreach ($p in $procs) { try { $p.Kill() } catch { } }
Start-Sleep -Seconds 5

$ok = $false
for ($i = 1; $i -le 90; $i++) {
    try {
        Copy-Item -LiteralPath $stage -Destination $tmp -Force -ErrorAction Stop
        Move-Item -LiteralPath $tmp   -Destination $live -Force -ErrorAction Stop
        $ok = $true
        W ('replaced app.asar on attempt {0}' -f $i)
        break
    } catch {
        if ($i -eq 90) { W ('replace failed: {0}' -f $_.Exception.Message) }
        Start-Sleep -Milliseconds 800
    }
}

if ($ok) {
    $want = (Get-FileHash -LiteralPath $stage -Algorithm SHA256).Hash.ToLower()
    $have = (Get-FileHash -LiteralPath $live  -Algorithm SHA256).Hash.ToLower()
    W ("staged $want")
    W ("live   $have")
    if ($have -eq $want) {
        W 'installed and verified'
    } else {
        W 'HASH MISMATCH -- live archive does not match the staged one'
        $ok = $false
    }
}

if (-not $ok) {
    W 'install did not complete'
    if ($Mode -eq 'relaunch') {
        W 'relaunching the app on whatever archive is there now'
        try { Start-Process -FilePath $exe } catch { W ("relaunch failed: {0}" -f $_.Exception.Message) }
    }
    exit 1
}

switch ($Mode) {
    'relaunch' {
        W 'relaunching'
        try { Start-Process -FilePath $exe } catch { W ("relaunch failed: {0}" -f $_.Exception.Message) }
    }
    'shutdown' {
        W ("shutting down in {0} s" -f $ShutdownDelaySeconds)
        shutdown /s /t $ShutdownDelaySeconds /c "Boot screen installed." | Out-Null
    }
}

W 'done'
