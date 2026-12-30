[CmdletBinding()]
param(
    [ValidateRange(1024, 65535)]
    [int]$Port,
    [string]$AppPath,
    [string]$PythonPath,
    [switch]$AttachOnly,
    [switch]$Activate
)

$ErrorActionPreference = 'Stop'
$automatic = -not $PSBoundParameters.ContainsKey('Port')
if (-not $AppPath) {
    $package = Get-AppxPackage -Name OpenAI.Codex | Sort-Object Version -Descending | Select-Object -First 1
    if ($package) { $AppPath = Join-Path $package.InstallLocation 'app\ChatGPT.exe' }
}
if (-not $AppPath -or -not (Test-Path -LiteralPath $AppPath -PathType Leaf)) {
    throw 'Codex Desktop executable not found. Specify its full path with -AppPath.'
}
$AppPath = (Resolve-Path -LiteralPath $AppPath).Path
$installed = Test-Path -LiteralPath (Join-Path $PSScriptRoot '..\.codex-monitor-v1.json') -PathType Leaf
$shortcutIcon = Join-Path $env:LOCALAPPDATA 'CodexMonitor\ChatGPT.ico'
if ($Activate -and $package -and -not $installed -and (Test-Path -LiteralPath $shortcutIcon)) {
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
$sourceInjector = Join-Path $PSScriptRoot '..\src\context_token_injector.py'
if (-not $installed -and (Test-Path -LiteralPath $sourceInjector -PathType Leaf)) {
    $injector = (Resolve-Path -LiteralPath $sourceInjector).Path
}
if (-not (Test-Path -LiteralPath $injector -PathType Leaf)) { throw 'Missing status bar injector.' }

function Get-FreeLoopbackPort {
    # Ask Windows for an ephemeral port. Electron must bind it itself, so
    # always verify the actual listener after releasing this reservation.
    $socket = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
    try {
        $socket.ExclusiveAddressUse = $true
        $socket.Start()
        return $socket.LocalEndpoint.Port
    } finally { $socket.Stop() }
}

function Get-MonitoredApp([int[]]$ProcessIds) {
    # Consider only main processes from the selected installation. Chromium
    # child processes may inherit the same debugging switches.
    $filter = ($ProcessIds | ForEach-Object { "ProcessId = $_" }) -join ' OR '
    foreach ($app in (Get-CimInstance Win32_Process -Filter $filter)) {
        $line = $app.CommandLine
        if ($app.ExecutablePath -ne $AppPath -or -not $line -or $line -match '(?:^|\s)"?--type[=\s]') { continue }
        $ports = [regex]::Matches($line, '(?:^|\s)"?--remote-debugging-port(?:=|\s+)"?([0-9]{1,5})"?(?=\s|$)')
        if ($ports.Count -ne 1) { continue }
        $number = [int]$ports[0].Groups[1].Value
        if ($number -lt 1024 -or $number -gt 65535) { continue }
        if ($line -match '(?:^|\s)"?--remote-debugging-address(?:=|\s+)"?([^\s"]+)' -and
            $Matches[1] -notin @('127.0.0.1', 'localhost')) {
            throw "Port $number is not a loopback-only listener."
        }
        [pscustomobject]@{ Port = $number; Owner = $app.ProcessId }
    }
}

function Test-ListenerPresent {
    return [Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners().Port -contains $Port
}

function Wait-CodexListener([int]$ExpectedOwner) {
    $timer = [Diagnostics.Stopwatch]::StartNew()
    while (-not (Test-ListenerPresent) -and $timer.Elapsed.TotalSeconds -lt 25) {
        Start-Sleep -Milliseconds 250
    }
    $listeners = @(Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue)
    foreach ($listener in $listeners) {
        $owner = Get-Process -Id $listener.OwningProcess -ErrorAction SilentlyContinue
        if ($listener.LocalAddress -notin @('127.0.0.1', '::1') -or $owner.Path -ne $AppPath -or
            ($ExpectedOwner -and $listener.OwningProcess -ne $ExpectedOwner)) {
            throw "Port $Port is not a loopback-only listener owned by this Codex installation."
        }
    }
    if ($listeners.LocalAddress -notcontains '127.0.0.1') {
        throw "No Codex DevTools listener on 127.0.0.1:$Port."
    }
    # The worker validates the owner again and discovers the renderer over
    # direct loopback HTTP. No second discovery request through a system proxy.
    return ($listeners | Where-Object LocalAddress -EQ '127.0.0.1' | Select-Object -First 1).OwningProcess
}

function Remove-RetiredStatusFiles([string]$Directory) {
    # Only retire tiny, regular files written by terminated workers. Preserve
    # the legacy port's diagnostics and unrelated or modified files.
    foreach ($file in (Get-ChildItem -LiteralPath $Directory -Filter 'composer-*.status' -File -ErrorAction SilentlyContinue)) {
        if ($file.FullName -eq $statusFile -or $file.Name -eq 'composer-9222.status' -or
            $file.Name -notmatch '^composer-[0-9]{4,5}\.status$' -or $file.Length -gt 24 -or
            ($file.Attributes -band [IO.FileAttributes]::ReparsePoint)) { continue }
        try {
            if ([IO.File]::ReadAllText($file.FullName) -cmatch '\A([1-9][0-9]{0,9}) stopped\r?\n\z' -and
                -not (Get-Process -Id ([int]$Matches[1]) -ErrorAction SilentlyContinue)) {
                Remove-Item -LiteralPath $file.FullName
            }
        } catch { continue }
    }
}

function Start-ComposerWorker {
    $alreadyRunning = Get-CimInstance Win32_Process -Filter "Name = 'python.exe' OR Name = 'pythonw.exe'" | Where-Object {
        $_.CommandLine -and $_.CommandLine -match '[\\/]context_token_injector\.py"?\s' -and
        $_.CommandLine -match "--composer-only\s+--port\s+$Port(?:\s|$)"
    } | Select-Object -First 1
    if ($alreadyRunning) {
        $prior = Get-Process -Id $alreadyRunning.ProcessId -ErrorAction SilentlyContinue
        if ($prior -and -not $prior.HasExited) {
            if ($alreadyRunning.CommandLine.IndexOf($injector, [StringComparison]::OrdinalIgnoreCase) -lt 0) {
                throw 'Another copy of Codex Monitor is already active on this port.'
            }
            if ($alreadyRunning.CommandLine -match "(?:^|\s)--owner-pid\s+$rendererPid(?:\s|$)") {
                return $prior
            }
            # On a quick restart the old worker can still report "attached"
            # until it detects that its owner exited. Let it finish its last
            # status write before assigning the same port to a new worker.
            if (-not $prior.WaitForExit(8000)) {
                throw 'Previous status bar worker is still running. Retry in a few seconds.'
            }
        }
    }
    $bundledCli = Join-Path (Split-Path -Parent $AppPath) 'resources\codex.exe'
    if (-not $env:CODEX_MONITOR_CLI -and (Test-Path -LiteralPath $bundledCli -PathType Leaf)) {
        $env:CODEX_MONITOR_CLI = $bundledCli
    }
    $directory = Split-Path -Parent $statusFile
    [IO.Directory]::CreateDirectory($directory) | Out-Null
    if ($automatic) { Remove-RetiredStatusFiles $directory }
    [IO.File]::WriteAllText($statusFile, '')
    return Start-Process -FilePath $PythonPath -ArgumentList @(
        '-B', ('"' + $injector + '"'), '--composer-only', '--port', $Port, '--interval', '2', '--quiet',
        '--owner-pid', $rendererPid,
        '--status-file', ('"' + $statusFile + '"')
    ) -WindowStyle Hidden -PassThru
}

# Serialize port selection as well as startup. Two concurrent shortcut clicks
# must not allocate separate ports for the same single-instance application.
$mutex = [Threading.Mutex]::new($false, 'Local\CodexMonitor.Composer.Launch')
$locked = $false
$portLocked = $false
$portMutex = $null
try {
    try { $locked = $mutex.WaitOne(30000) }
    catch [Threading.AbandonedMutexException] { $locked = $true }
    if (-not $locked) { throw 'Another status bar launch is still in progress.' }
    $running = @(Get-Process -Name $appName -ErrorAction SilentlyContinue | Where-Object Path -EQ $AppPath)
    $expectedOwner = 0
    if ($automatic) {
        if ($running) {
            $active = @(Get-MonitoredApp $running.Id)
            if ($active.Count -gt 1) { throw 'Multiple monitored instances found. Specify -Port.' }
            if (-not $active) {
                if ($Activate -and -not $AttachOnly) { Start-Process -FilePath $AppPath }
                throw 'ChatGPT is already open without port information. Quit it completely after active tasks finish, then use the monitored shortcut.'
            }
            $Port = $active[0].Port
            $expectedOwner = $active[0].Owner
        } elseif ($AttachOnly) {
            throw 'No monitored ChatGPT process to attach to.'
        } else {
            $Port = Get-FreeLoopbackPort
        }
    }
    # Keep the per-port lock for compatibility with earlier launchers.
    $portMutex = [Threading.Mutex]::new($false, "Local\CodexMonitor.Composer.$Port")
    try { $portLocked = $portMutex.WaitOne(5000) }
    catch [Threading.AbandonedMutexException] { $portLocked = $true }
    if (-not $portLocked) { throw 'Another status bar launch is still in progress.' }
    $statusFile = Join-Path $env:LOCALAPPDATA "CodexMonitor\composer-$Port.status"
    $launchApp = $automatic -and -not $running
    if (-not $automatic -and -not (Test-ListenerPresent)) {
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
            $launchApp = $true
        }
    }
    if ($launchApp) {
        $started = Start-Process -FilePath $AppPath -PassThru -ArgumentList "--remote-debugging-address=127.0.0.1 --remote-debugging-port=$Port"
        $expectedOwner = $started.Id
    }
    $rendererPid = Wait-CodexListener $expectedOwner
    if ($Activate -and -not $AttachOnly -and $running) {
        # Forward activation to the running single instance.
        Start-Process -FilePath $AppPath
    }
    $worker = Start-ComposerWorker
} finally {
    if ($portLocked) { $portMutex.ReleaseMutex() }
    if ($portMutex) { $portMutex.Dispose() }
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
