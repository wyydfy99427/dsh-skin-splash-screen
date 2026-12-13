# apply-install.ps1 - the detached half of the swap.
#
# Why a separate script: installing has to close the app, and the agent usually
# runs inside that app, so an inline install kills itself somewhere between
# "copied the file" and "verified the hash" -- exactly the window where a
# half-install lives. This runs as a scheduled task, which is a separate root
# process and therefore survives the parent's death.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\apply-install.ps1 -Mode relaunch
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\apply-install.ps1 -Mode shutdown -SettleSeconds 15
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\apply-install.ps1 -DryRun
#
# All the actual work (backup, swap, hash verify, rollback) lives in
# install_asar.ps1, which has been the proven path since the first install. This
# file only adds the things a background task needs: a settle delay so the agent
# can finish its message, and a relaunch (or shutdown) at the end. Reusing
# install_asar.ps1 instead of reimplementing the copy loop here is the point:
# the one path that has actually worked keeps working.
#
# ASCII only: Windows PowerShell 5.1 reads a BOM-less UTF-8 script as ANSI, so
# non-ASCII comments become parse errors there.

[CmdletBinding()]
param(
    # relaunch = start the app again; shutdown = power off (for "I'll check tomorrow")
    [ValidateSet('relaunch', 'shutdown')]
    [string]$Mode = 'relaunch',
    # give the agent time to finish its last message before we kill anything
    [int]$SettleSeconds = 15,
    [int]$ShutdownDelaySeconds = 30,
    [switch]$DryRun,
    # Same swap, but leave the app closed afterwards. Restore uses this: the
    # caller asked for the old archive, not for the app to come back up.
    [switch]$NoRelaunch,
    [string]$Live = '',
    [string]$AppName = ''
)

$ErrorActionPreference = 'Continue'
. (Join-Path $PSScriptRoot '_app.ps1')

$root  = Split-Path -Parent $PSScriptRoot
$stage = Join-Path $root 'build\app.asar'
$logDir = Join-Path $root 'build'
$log   = Join-Path $logDir ('install-log-{0}.txt' -f (Get-Date).ToString('yyyyMMdd-HHmmss'))

# The log directory may not exist yet on a fresh project, and Add-Content to a
# missing directory is a non-terminating error that try/catch does not absorb.
New-Item -ItemType Directory -Force -Path $logDir | Out-Null

$live    = if ($Live)    { $Live }    else { Resolve-LiveAsar }
$appName = if ($AppName) { $AppName } else { Resolve-AppName $live }
$exe     = Resolve-AppExe $live

function W([string]$m) {
    $line = ('{0}  {1}' -f (Get-Date).ToString('HH:mm:ss'), $m)
    Write-Output $line
    try { Add-Content -LiteralPath $log -Value $line -Encoding UTF8 -ErrorAction Stop } catch { }
}

W ('install start (mode={0})' -f $Mode)
W ("log    $log")
W ("live   $live")
W ("exe    $exe")
W ("staged $stage")
W ("settle $SettleSeconds")

if (-not (Test-Path -LiteralPath $stage)) {
    W 'ABORT: staged archive missing (run build_boot_page.py + repack_asar.py)'
    exit 1
}

$stagedSha = (Get-FileHash -LiteralPath $stage -Algorithm SHA256).Hash.ToLowerInvariant()
W ('staged {0:N0} B  sha {1}' -f (Get-Item -LiteralPath $stage).Length, $stagedSha)

if ($DryRun) {
    W 'dry run: not closing anything, not swapping'
    exit 0
}

W ('settling {0} s so the agent can finish its message ...' -f $SettleSeconds)
Start-Sleep -Seconds $SettleSeconds

# install_asar.ps1 -Wait owns the hard part: it probes whether the archive
# handle is actually free (not whether the process count is zero) and force
# kills anything still holding it, up to a 3 minute deadline.
W 'running install_asar.ps1 -Wait -Install'
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'install_asar.ps1') `
    -Wait -Install -Live $live -AppName $appName *>&1 |
    ForEach-Object { W ("  $_") }
$rc = $LASTEXITCODE
W ('install_asar.ps1 exit {0}' -f $rc)

$have = ''
if (Test-Path -LiteralPath $live) {
    $have = (Get-FileHash -LiteralPath $live -Algorithm SHA256).Hash.ToLowerInvariant()
}
W ("live   $have")

if ($rc -ne 0 -or $have -ne $stagedSha) {
    W 'INSTALL FAILED - live archive does not match the staged one'
    if ($Mode -eq 'relaunch') {
        W 'relaunching on whatever archive is there now, so the machine is usable'
        try { Start-Process -FilePath $exe } catch { W ("relaunch failed: {0}" -f $_.Exception.Message) }
    }
    W 'done'
    exit 1
}

W 'installed and verified'

if ($NoRelaunch) {
    W 'leaving the app closed (-NoRelaunch)'
} elseif ($Mode -eq 'shutdown') {
    W ('shutting down in {0} s' -f $ShutdownDelaySeconds)
    shutdown /s /t $ShutdownDelaySeconds /c "Boot screen installed." | Out-Null
} else {
    W 'relaunching'
    Start-Sleep -Seconds 2
    try { Start-Process -FilePath $exe } catch { W ("relaunch failed: {0}" -f $_.Exception.Message) }
}

W 'done'
exit 0
