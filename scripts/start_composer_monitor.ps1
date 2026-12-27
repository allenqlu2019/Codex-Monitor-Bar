[CmdletBinding()]
param(
    [ValidateRange(1024, 65535)]
    [int]$Port = 9222,
    [string]$AppPath,
    [string]$PythonPath,
    [switch]$AttachOnly,
    [switch]$Activate
)

$ErrorActionPreference = 'Stop'
if (-not $AppPath) {
    $package = Get-AppxPackage -Name OpenAI.Codex | Sort-Object Version -Descending | Select-Object -First 1
    if ($package) { $AppPath = Join-Path $package.InstallLocation 'app\ChatGPT.exe' }
}
if (-not $AppPath -or -not (Test-Path -LiteralPath $AppPath -PathType Leaf)) {
    throw 'Codex Desktop executable not found. Specify its full path with -AppPath.'
}
$AppPath = (Resolve-Path -LiteralPath $AppPath).Path
$shortcutIcon = Join-Path $env:LOCALAPPDATA 'CodexMonitor\ChatGPT.ico'
if ($Activate -and $package -and -not (Test-Path -LiteralPath (Join-Path $PSScriptRoot '..\.codex-monitor-v1.json')) -and (Test-Path -LiteralPath $shortcutIcon)) {
    try {
        . (Join-Path $PSScriptRoot 'composer_shortcut_icon.ps1')
        Sync-ComposerShortcutIcon $AppPath $shortcutIcon
    } catch {
        Write-Warning 'The shortcut icon could not be refreshed. Continuing with the installed icon.'
    }
}
$appName = [IO.Path]::GetFileNameWithoutExtension($AppPath)
if (-not $PythonPath) { $PythonPath = (Get-Command python.exe -ErrorAction Stop).Source }
$PythonPath = (Resolve-Path -LiteralPath $PythonPath).Path
$injector = Join-Path $PSScriptRoot 'context_token_injector.py'
if (-not (Test-Path -LiteralPath $injector -PathType Leaf)) {
    $injector = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\src\context_token_injector.py')).Path
}
$statusFile = Join-Path $env:LOCALAPPDATA "CodexMonitor\composer-$Port.status"

function Test-ListenerPresent {
    return [Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners().Port -contains $Port
}

function Wait-CodexRenderer {
    $timer = [Diagnostics.Stopwatch]::StartNew()
    while (-not (Test-ListenerPresent) -and $timer.Elapsed.TotalSeconds -lt 25) {
        Start-Sleep -Milliseconds 250
    }
    $listeners = @(Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue)
    foreach ($listener in $listeners) {
        $owner = Get-Process -Id $listener.OwningProcess -ErrorAction SilentlyContinue
        if ($listener.LocalAddress -notin @('127.0.0.1', '::1') -or $owner.Path -ne $AppPath) {
            throw "Port $Port is not a loopback-only listener owned by this Codex installation."
        }
    }
    if ($listeners.LocalAddress -notcontains '127.0.0.1') {
        throw "No Codex DevTools listener on 127.0.0.1:$Port."
    }
    do {
        try {
            $targets = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/json" -TimeoutSec 2 -MaximumRedirection 0
            $main = $targets | Where-Object {
                $_.type -eq 'page' -and $_.webSocketDebuggerUrl -and
                $_.url -match '^app://(?:codex/|-/index\.html(?:[?#]|$))'
            }
            if ($main) {
                return ($listeners | Where-Object LocalAddress -EQ '127.0.0.1' | Select-Object -First 1).OwningProcess
            }
        } catch {
            # Chromium can open the port before publishing a page target.
        }
        Start-Sleep -Milliseconds 500
    } while ($timer.Elapsed.TotalSeconds -lt 25)
    throw "Codex did not expose a loopback DevTools renderer on port $Port with the standard Electron flags."
}

function Start-ComposerWorker {
    $alreadyRunning = Get-CimInstance Win32_Process -Filter "Name = 'python.exe' OR Name = 'pythonw.exe'" | Where-Object {
        $_.CommandLine -and $_.CommandLine -match '[\\/]context_token_injector\.py"?\s' -and
        $_.CommandLine -match "--composer-only\s+--port\s+$Port(?:\s|$)"
    } | Select-Object -First 1
    if ($alreadyRunning) {
        if ($alreadyRunning.CommandLine.IndexOf($injector, [StringComparison]::OrdinalIgnoreCase) -lt 0) {
            throw 'Another copy of Codex Monitor is already active on this port.'
        }
        return Get-Process -Id $alreadyRunning.ProcessId -ErrorAction Stop
    }
    $bundledCli = Join-Path (Split-Path -Parent $AppPath) 'resources\codex.exe'
    if (-not $env:CODEX_MONITOR_CLI -and (Test-Path -LiteralPath $bundledCli -PathType Leaf)) {
        $env:CODEX_MONITOR_CLI = $bundledCli
    }
    [IO.Directory]::CreateDirectory((Split-Path -Parent $statusFile)) | Out-Null
    [IO.File]::WriteAllText($statusFile, '')
    return Start-Process -FilePath $PythonPath -ArgumentList @(
        '-B', ('"' + $injector + '"'), '--composer-only', '--port', $Port, '--interval', '2', '--quiet',
        '--owner-pid', $rendererPid,
        '--status-file', ('"' + $statusFile + '"')
    ) -WindowStyle Hidden -PassThru
}

# Serialize double-clicks only during startup. The worker exits with the app.
$mutex = [Threading.Mutex]::new($false, "Local\CodexMonitor.Composer.$Port")
$locked = $false
try {
    try { $locked = $mutex.WaitOne(30000) }
    catch [Threading.AbandonedMutexException] { $locked = $true }
    if (-not $locked) { throw 'Another status bar launch is still in progress.' }
    $running = @(Get-Process -Name $appName -ErrorAction SilentlyContinue | Where-Object Path -EQ $AppPath)
    if (-not (Test-ListenerPresent)) {
        if ($running) {
            # Another click might have started Electron just before it bound the port.
            for ($i = 0; $i -lt 12 -and -not (Test-ListenerPresent); $i++) {
                Start-Sleep -Milliseconds 250
            }
            $running = @(Get-Process -Name $appName -ErrorAction SilentlyContinue | Where-Object Path -EQ $AppPath)
        }
        if (-not (Test-ListenerPresent)) {
            if ($running) {
                if ($Activate -and -not $AttachOnly) { Start-Process -FilePath $AppPath }
                throw "ChatGPT is already open without port $Port. Quit it completely (including the tray) after active tasks finish, then use the monitored ChatGPT shortcut."
            }
            if ($AttachOnly) { throw "No Codex DevTools listener on port $Port." }
            Start-Process -FilePath $AppPath -ArgumentList "--remote-debugging-address=127.0.0.1 --remote-debugging-port=$Port"
        }
    }
    $rendererPid = Wait-CodexRenderer
    if ($Activate -and -not $AttachOnly -and $running) {
        # Forward activation to the running single instance.
        Start-Process -FilePath $AppPath
    }
    $worker = Start-ComposerWorker
} finally {
    if ($locked) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}

# Spawning Python is not proof that a composer exists in the current renderer.
$timer = [Diagnostics.Stopwatch]::StartNew()
do {
    if ($worker.HasExited) { throw "Composer worker exited before the bar appeared (code $($worker.ExitCode))." }
    $status = Get-Content -LiteralPath $statusFile -Raw -ErrorAction SilentlyContinue
    if ($status -match "^$($worker.Id) (attached|clipped)\s*$") {
        Write-Output "Composer status bar $($Matches[1]) on port $Port."
        return
    }
    Start-Sleep -Milliseconds 300
} while ($timer.Elapsed.TotalSeconds -lt 20)
if ($status -match "^$($worker.Id) waiting\s*$") {
    Write-Output 'Connected. Waiting for a visible composer in a conversation.'
    return
}
throw 'Composer worker started but did not confirm a visible status bar.'
