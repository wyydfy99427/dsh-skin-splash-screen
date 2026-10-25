# _app.ps1 - resolves "which app owns this asar".
#
# Dot-sourced by install_asar.ps1 and apply-install.ps1. No machine path is
# hard-coded here: the archive is found by asking the OS which running
# executable owns a resources\app.asar.
#
# ASCII only on purpose: Windows PowerShell 5.1 reads a BOM-less UTF-8 script as
# ANSI, which turns non-ASCII comments into parse errors.

function Get-ProcessAncestry {
    $ids = New-Object System.Collections.Generic.List[int]
    $cur = $PID
    for ($i = 0; $i -lt 16 -and $cur -gt 0; $i++) {
        $ids.Add($cur)
        $parent = Get-CimInstance Win32_Process -Filter "ProcessId=$cur" -ErrorAction SilentlyContinue
        if (-not $parent) { break }
        $cur = [int]$parent.ParentProcessId
    }
    ,$ids.ToArray()
}

function Test-OwnerAsar([string]$ExePath) {
    if (-not $ExePath) { return '' }
    $candidate = Join-Path (Split-Path -Parent $ExePath) 'resources\app.asar'
    if (Test-Path -LiteralPath $candidate) { return $candidate }
    return ''
}

function Resolve-LiveAsar {
    if ($env:DSH_APP_ASAR -and (Test-Path -LiteralPath $env:DSH_APP_ASAR)) {
        return $env:DSH_APP_ASAR
    }

    # 1) walk our own ancestry: the agent shell usually runs under the app
    foreach ($id in (Get-ProcessAncestry)) {
        if ($id -eq $PID) { continue }
        $p = Get-Process -Id $id -ErrorAction SilentlyContinue
        if (-not $p) { continue }
        try { $exe = $p.Path } catch { $exe = '' }
        $hit = Test-OwnerAsar $exe
        if ($hit) { return $hit }
    }

    # 2) any running process that owns one
    $candidates = @(
        Get-Process -ErrorAction SilentlyContinue | ForEach-Object {
            try { Test-OwnerAsar $_.Path } catch { '' }
        } | Where-Object { $_ } | Select-Object -Unique
    )
    if ($candidates.Count -eq 1) { return $candidates[0] }
    if ($candidates.Count -gt 1) {
        $list = ($candidates | ForEach-Object { "  $_" }) -join [Environment]::NewLine
        throw ("several apps own a resources\app.asar; pass -Live explicitly:" +
               [Environment]::NewLine + $list)
    }
    throw 'no running app with resources\app.asar found; pass -Live <path to app.asar>'
}

# <app dir>\resources\app.asar -> "<app dir leaf>" (usually equals the process name)
function Resolve-AppName([string]$LiveAsar) {
    return (Split-Path -Leaf (Split-Path -Parent (Split-Path -Parent $LiveAsar)))
}

# The app's launcher executable, excluding uninstallers/updaters.
function Resolve-AppExe([string]$LiveAsar) {
    $appDir = Split-Path -Parent (Split-Path -Parent $LiveAsar)
    $leaf = Split-Path -Leaf $appDir
    $exact = Join-Path $appDir ($leaf + '.exe')
    if (Test-Path -LiteralPath $exact) { return $exact }
    $candidates = @(
        Get-ChildItem -LiteralPath $appDir -Filter '*.exe' -ErrorAction SilentlyContinue |
            Where-Object { $_.BaseName -notmatch '^(uninstall|update|elevate)' } |
            Sort-Object Length -Descending
    )
    if ($candidates.Count -gt 0) { return $candidates[0].FullName }
    throw "no launcher executable found in $appDir"
}
