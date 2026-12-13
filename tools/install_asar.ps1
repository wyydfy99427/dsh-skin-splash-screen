# Install (or roll back) the patched app.asar that carries the Shorekeeper boot screen.
#
#   .\tools\install_asar.ps1 -Check          # inspect only, changes nothing
#   .\tools\install_asar.ps1 -Wait           # wait for DeepSeek Harness to exit, then install
#   .\tools\install_asar.ps1 -Install        # install now (refuses while the app runs)
#   .\tools\install_asar.ps1 -Restore        # put the original app.asar back
#
# The live app.asar cannot be replaced while the app runs: Windows keeps the
# file open without FILE_SHARE_DELETE. That is why -Wait exists.

[CmdletBinding()]
param(
    [switch]$Check,
    [switch]$Wait,
    [switch]$Install,
    [switch]$Restore,
    # Skips the "app is running" guard. Only for rehearsing against a scratch
    # -Live path; the installer never passes this.
    [switch]$Force,
    # Override the live archive path. Empty means "derive it from the running
    # app" (see Resolve-LiveAsar below). Only needed for a rehearsal against a
    # scratch copy, or when several Electron apps are running at once.
    [string]$Live = '',
    # Override the process name used for the "app is running" guard. Empty means
    # "derive it from the archive path".
    [string]$AppName = '',
    # Where verified backups are kept. Override for a rehearsal so its scratch
    # backups never mix with the real ones.
    [string]$BackupDir = ''
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$root      = Split-Path -Parent $PSScriptRoot
$staged    = Join-Path $root 'build\app.asar'
$backupDir = if ($BackupDir) { $BackupDir } else { Join-Path $root 'build\asar-backup' }

# ---------------------------------------------------------------- discovery
# Nothing here is hard-coded to one machine: _app.ps1 finds the archive by asking
# which running executable owns a resources\app.asar.
. (Join-Path $PSScriptRoot '_app.ps1')

$live    = if ($Live)    { $Live }    else { Resolve-LiveAsar }
$AppName = if ($AppName) { $AppName } else { Resolve-AppName $live }
$appName = $AppName

function Get-AppProcesses {
    # -NoEnumerate keeps this a real array even when exactly one process matches;
    # a bare @() return unrolls to a scalar, and under Set-StrictMode a scalar has
    # no .Count, which is what killed the first v2 install.
    Write-Output -NoEnumerate @(Get-Process -Name $appName -ErrorAction SilentlyContinue)
}

function Get-Sha256([string]$Path) {
    (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Test-ArchiveWritable {
    # The real readiness test. The process count is not: an Electron app can
    # leave behind a child that taskkill refuses to end ("The operation
    # attempted is not supported"), and then a count-based wait spins until its
    # deadline even though nothing still holds the archive. What actually blocks
    # the swap is the file handle, so ask the handle.
    if (-not (Test-Path -LiteralPath $live)) { return $true }
    try {
        $fs = [System.IO.File]::Open($live, 'Open', 'ReadWrite', 'None')
        $fs.Close()
        $fs.Dispose()
        return $true
    } catch {
        return $false
    }
}

function Stop-AppProcesses {
    # taskkill can give up on a child process; Stop-Process -Force usually
    # succeeds where it does. Failures are ignored on purpose -- the probe, not
    # this function, decides whether the handle is gone.
    foreach ($p in @(Get-Process -Name $appName -ErrorAction SilentlyContinue)) {
        try { Stop-Process -Id $p.Id -Force -ErrorAction Stop } catch { }
    }
}

function Wait-ForExit {
    if (Test-ArchiveWritable) {
        Write-Host 'archive is already writable; no wait needed.'
        return
    }
    $procs = @(Get-AppProcesses)
    Write-Host ("waiting for {0} process(es) of {1} to release the archive ..." -f $procs.Count, $appName)
    $deadline = (Get-Date).AddMinutes(3)
    $nextKill = (Get-Date).AddSeconds(5)
    while (-not (Test-ArchiveWritable)) {
        if ((Get-Date) -gt $deadline) {
            throw 'timed out waiting for the live archive to become writable'
        }
        Start-Sleep -Milliseconds 500
        # Anything still holding a handle gets another force-kill every few
        # seconds, so a stubborn child cannot outlast the deadline.
        if ((Get-Date) -ge $nextKill) {
            $nextKill = (Get-Date).AddSeconds(5)
            Stop-AppProcesses
        }
    }
    Start-Sleep -Milliseconds 500   # let the last handle close cleanly
    Write-Host 'archive is writable.'
}

function Show-State {
    Write-Host ''
    Write-Host "live    $live"
    if (Test-Path -LiteralPath $live) {
        $len = (Get-Item -LiteralPath $live).Length
        Write-Host ("        {0:N0} B  sha256 {1}" -f $len, (Get-Sha256 $live))
    } else {
        Write-Host '        MISSING'
    }
    Write-Host "staged  $staged"
    if (Test-Path -LiteralPath $staged) {
        $len = (Get-Item -LiteralPath $staged).Length
        Write-Host ("        {0:N0} B  sha256 {1}" -f $len, (Get-Sha256 $staged))
    } else {
        Write-Host '        MISSING - run: python tools\build_boot_page.py ; python tools\repack_asar.py'
    }
    $procs = @(Get-AppProcesses)
    Write-Host ("running {0} process(es)" -f $procs.Count)
    if (Test-Path -LiteralPath $backupDir) {
        $files = @(Get-ChildItem -LiteralPath $backupDir -Filter 'app.asar.*' -ErrorAction SilentlyContinue)
        if ($files.Count -gt 0) {
            Write-Host 'backups:'
            foreach ($f in $files) { Write-Host ("        {0}  {1:N0} B" -f $f.Name, $f.Length) }
        }
    }
}

if (-not ($Check -or $Wait -or $Install -or $Restore)) {
    Show-State
    Write-Host ''
    Write-Host 'pass -Check, -Wait, -Install or -Restore'
    exit 0
}

if ($Check) { Show-State; exit 0 }

# ---------------------------------------------------------------- restore
if ($Restore) {
    if (-not (Test-Path -LiteralPath $backupDir)) { throw "no backup directory at $backupDir" }
    $latest = Get-ChildItem -LiteralPath $backupDir -Filter 'app.asar.*' |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if (-not $latest) { throw "no backup archive in $backupDir" }
    Write-Host ("restoring {0} ({1:N0} B)" -f $latest.Name, $latest.Length)
    if (-not $Force -and -not (Test-ArchiveWritable)) { Wait-ForExit }
    Copy-Item -LiteralPath $latest.FullName -Destination $live -Force
    Write-Host ("restored sha256 {0}" -f (Get-Sha256 $live))
    exit 0
}

# ---------------------------------------------------------------- install
if (-not (Test-Path -LiteralPath $staged)) { throw "staged archive missing: $staged" }
$running = if ($Force) { 0 } elseif (Test-ArchiveWritable) { 0 } else { 1 }
if ($running -gt 0) {
    if ($Wait) { Wait-ForExit } else { throw "$appName is running; use -Wait or close it first" }
}

New-Item -ItemType Directory -Force -Path $backupDir | Out-Null
$stamp  = Get-Date -Format 'yyyyMMdd-HHmmss'
$backup = Join-Path $backupDir ("app.asar.{0}" -f $stamp)

Write-Host ("backing up live archive -> {0}" -f $backup)
Copy-Item -LiteralPath $live -Destination $backup -Force
if ((Get-Sha256 $backup) -ne (Get-Sha256 $live)) { throw 'backup verification failed; nothing changed' }
Write-Host 'backup verified.'

Write-Host 'installing patched archive ...'
Copy-Item -LiteralPath $staged -Destination $live -Force

$want = Get-Sha256 $staged
$got  = Get-Sha256 $live
if ($want -ne $got) {
    Write-Host 'COPIED ARCHIVE MISMATCH - rolling back'
    Copy-Item -LiteralPath $backup -Destination $live -Force
    throw "install failed (want $want, got $got); original restored"
}

Write-Host ''
Write-Host 'installed.'
Write-Host ("  live sha256 {0}" -f $got)
Write-Host ("  backup      {0}" -f $backup)
Write-Host ''
Write-Host ("next launch of {0} shows the custom boot screen." -f $appName)
Write-Host 'to undo:  powershell -ExecutionPolicy Bypass -File tools\install_asar.ps1 -Restore'
