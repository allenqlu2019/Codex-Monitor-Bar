[CmdletBinding()]
param([switch]$Remove)

# Windows PowerShell 5.1. This installer owns only its manifest, the files
# listed in it and its own launch shortcut. It never opens or stops ChatGPT.
$ErrorActionPreference = 'Stop'
$shortcutName = 'ChatGPT · Status Bar'
$chinese = [Globalization.CultureInfo]::CurrentUICulture.TwoLetterISOLanguageName -eq 'zh'

function Get-SetupText([string]$English, [string]$Chinese) {
    if ($chinese) { return $Chinese }
    return $English
}

function Assert-RegularPath([string]$Path) {
    $item = Get-Item -LiteralPath $Path -Force -ErrorAction SilentlyContinue
    if ($item -and ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Refusing to modify a linked path: $Path"
    }
}

# Keep rollback copies next to their targets. A redirected Start menu can be
# on a different drive. No directory tree is ever recursively removed.
function Set-SetupFile([string]$Target, [string]$Source) {
    Assert-RegularPath $Target
    $backup = $null
    if (Test-Path -LiteralPath $Target -PathType Leaf) {
        $backup = $Target + '.' + [guid]::NewGuid().ToString('N') + '.bak'
        [IO.File]::Move($Target, $backup)
    }
    $changes.Push(@{ target = $Target; backup = $backup })
    if ($Source) { [IO.File]::Copy($Source, $Target) }
}

function Invoke-StatusBarSetup {
    param(
        [Parameter(Mandatory)][string]$Programs,
        [Parameter(Mandatory)][string]$LocalAppData,
        [string]$AppPath,
        [switch]$Uninstall
    )
    $base = Join-Path $LocalAppData 'CodexMonitor'
    $root = Join-Path $base 'bar'
    $source = Split-Path -Parent $PSScriptRoot
    $shortcut = Join-Path $Programs ($shortcutName + '.lnk')
    $launcher = Join-Path $root 'scripts\launch_composer_monitor.pyw'
    $arguments = '-B "' + $launcher + '"'
    $manifest = Join-Path $root '.codex-monitor-v1.json'
    foreach ($folder in @($base, $root, (Join-Path $root 'runtime'), (Join-Path $root 'scripts'))) {
        Assert-RegularPath $folder
    }
    Assert-RegularPath $manifest
    Assert-RegularPath $shortcut
    $required = @(
        'LICENSE', 'Uninstall.cmd', 'scripts\install_windows.ps1', 'scripts\shell_link.cs',
        'scripts\composer_metrics.py', 'scripts\pricing.json', 'scripts\composer_status.js',
        'scripts\context_token_injector.py', 'scripts\context_token_inspector.py',
        'scripts\launch_composer_monitor.pyw', 'scripts\start_composer_monitor.ps1',
        'scripts\composer_shortcut_icon.ps1'
    )
    $optional = @('WINDOWS.md', 'THIRD_PARTY_NOTICES.md')
    # Exact CPython 3.14 Windows x64 embeddable payload. No wildcard copy from
    # the repository, downloads directory, installation directory or manifest.
    $runtime = @(
        '_asyncio.pyd','_bz2.pyd','_ctypes.pyd','_decimal.pyd','_elementtree.pyd',
        '_hashlib.pyd','_lzma.pyd','_multiprocessing.pyd','_overlapped.pyd','_queue.pyd',
        '_remote_debugging.pyd','_socket.pyd','_sqlite3.pyd','_ssl.pyd','_uuid.pyd',
        '_wmi.pyd','_zoneinfo.pyd','_zstd.pyd','libcrypto-3.dll','libffi-8.dll',
        'libssl-3.dll','libtommath.dll','LICENSE.txt','pyexpat.pyd','python.cat',
        'python.exe','python3.dll','python314._pth','python314.dll','python314.zip',
        'pythonw.exe','select.pyd','sqlite3.dll','unicodedata.pyd','vcruntime140_1.dll',
        'vcruntime140.dll','winsound.pyd'
    ) | ForEach-Object { 'runtime\' + $_ }
    $allowed = $required + $optional + $runtime + @('ChatGPT.ico')
    $old = @{}
    if (Test-Path -LiteralPath $manifest -PathType Leaf) {
        $record = Get-Content -LiteralPath $manifest -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($record.product -ne 'CodexMonitor.Windows.Bar/1' -or -not $record.files) {
            throw "Unexpected installation manifest: $manifest"
        }
        foreach ($entry in $record.files.PSObject.Properties) {
            if ($entry.Name -notin $allowed -or $entry.Value -notmatch '^[0-9a-f]{64}$') {
                throw "Unexpected file in installation manifest: $($entry.Name)"
            }
            $old[$entry.Name] = $entry.Value
        }
    } elseif ($Uninstall) {
        Write-Host (Get-SetupText 'Status Bar is not installed.' '当前用户没有安装此状态栏。')
        return
    }

    if (-not ('CodexMonitor.DesktopShortcut' -as [type])) {
        Add-Type -Path (Join-Path $PSScriptRoot 'shell_link.cs')
    }
    $ownLink = $false
    if (Test-Path -LiteralPath $shortcut) {
        if ($old.Count -gt 0) {
            try {
                $link = [CodexMonitor.DesktopShortcut]::Read($shortcut)
                $ownLink = $link.Arguments -eq $arguments -and $link.TargetPath -and
                    [IO.Path]::GetFullPath($link.TargetPath) -eq [IO.Path]::GetFullPath($record.pythonw)
            } catch {
                # Leave an unreadable shortcut untouched.
            }
        }
        if (-not $ownLink -and -not $Uninstall) {
            throw "A different shortcut already exists. Rename it first: $shortcut"
        }
    }
    $sources = @{}
    $new = @{}
    $changes = [Collections.Stack]::new()
    $scratch = Join-Path $base ('.setup-' + [guid]::NewGuid().ToString('N'))
    $tempManifest = Join-Path $scratch 'manifest.json'
    $tempShortcut = Join-Path $scratch ($shortcutName + '.lnk')
    $tempIcon = Join-Path $scratch 'ChatGPT.ico'
    $commit = $false
    try {
        if (-not $Uninstall) {
            if (-not $AppPath -or -not (Test-Path -LiteralPath $AppPath -PathType Leaf)) {
                throw (Get-SetupText 'Install the Microsoft Store ChatGPT app first.' '请先安装微软商店版 ChatGPT。')
            }
            [IO.Directory]::CreateDirectory($scratch) | Out-Null
            $bundled = Test-Path -LiteralPath (Join-Path $source 'runtime')
            if ($bundled) {
                $required += $runtime
                $python = Join-Path $source 'runtime\python.exe'
                $pythonw = Join-Path $root 'runtime\pythonw.exe'
            } else {
                $external = Get-Command pythonw.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
                if (-not $external -or $external.Source -like '*\Microsoft\WindowsApps\*') {
                    throw (Get-SetupText 'Use the Windows release with Python included, or install Python 3.10+.' '请下载内含 Python 的 Windows 发布包，或安装 Python 3.10 以上版本。')
                }
                $pythonw = $external.Source
                $python = Join-Path (Split-Path -Parent $pythonw) 'python.exe'
            }
            foreach ($name in ($required + $optional)) {
                # Keep the installed paths from v1.0 for in-place upgrades.
                $relative = switch ($name) {
                    'WINDOWS.md' { 'docs\windows.md' }
                    { $_ -in @('scripts\composer_metrics.py', 'scripts\pricing.json', 'scripts\composer_status.js',
                               'scripts\context_token_injector.py', 'scripts\context_token_inspector.py') } {
                        'src\' + (Split-Path -Leaf $name)
                    }
                    default { $name }
                }
                $file = Join-Path $source $relative
                if (Test-Path -LiteralPath $file -PathType Leaf) {
                    $sources[$name] = $file
                } elseif ($name -in $required) { throw "Incomplete package. Missing $name" }
            }
            & $python -I -B -S -c 'import sys; sys.exit(sys.version_info < (3, 10))'
            if ($LASTEXITCODE -ne 0) { throw 'Python 3.10 or later is required.' }
            . (Join-Path $PSScriptRoot 'composer_shortcut_icon.ps1')
            Sync-ComposerShortcutIcon $AppPath $tempIcon
            $sources['ChatGPT.ico'] = $tempIcon
            foreach ($name in $sources.Keys) { $new[$name] = (Get-FileHash -LiteralPath $sources[$name]).Hash }
            $data = @{ product = 'CodexMonitor.Windows.Bar/1'; files = $new; pythonw = $pythonw }
            $data | ConvertTo-Json -Depth 3 | Set-Content -LiteralPath $tempManifest -Encoding UTF8
        }

        # Preflight before replacing anything. A user file unknown to the
        # manifest or modified since installation is never silently replaced.
        $plan = @(foreach ($name in (@($old.Keys) + @($new.Keys) | Sort-Object -Unique)) {
            $target = Join-Path $root $name
            Assert-RegularPath $target
            if (Test-Path -LiteralPath $target) {
                $hash = (Get-FileHash -LiteralPath $target).Hash
                if (-not $old.ContainsKey($name) -or $old[$name] -ne $hash) {
                    if ($new.ContainsKey($name)) { throw "Preserving locally changed file. Move it before updating: $target" }
                    Write-Warning "Preserved local file: $target"
                    continue
                }
                if ($new[$name] -eq $hash) { continue }
            } elseif (-not $new.ContainsKey($name)) { continue }
            $name
        })
        if (-not $Uninstall) {
            foreach ($path in @($Programs, (Join-Path $root 'scripts'))) {
                [IO.Directory]::CreateDirectory($path) | Out-Null
            }
            if ($bundled) { [IO.Directory]::CreateDirectory((Join-Path $root 'runtime')) | Out-Null }
        }
        foreach ($name in $plan) {
            Set-SetupFile (Join-Path $root $name) $sources[$name]
        }
        if ($Uninstall) {
            if ($ownLink) { Set-SetupFile $shortcut $null }
            Set-SetupFile $manifest $null
        } else {
            $installedPython = Join-Path (Split-Path -Parent $pythonw) 'python.exe'
            & $installedPython -I -B -S (Join-Path $root 'scripts\context_token_injector.py') --help | Out-Null
            if ($LASTEXITCODE -ne 0) { throw 'Installed runtime self-test failed.' }
            [CodexMonitor.DesktopShortcut]::Write(
                $tempShortcut, $pythonw, (Join-Path $root 'scripts'), $arguments, (Join-Path $root 'ChatGPT.ico'))
            Set-SetupFile $manifest $tempManifest
            Set-SetupFile $shortcut $tempShortcut
        }
        $commit = $true
    } finally {
        foreach ($change in $changes) {
            if ($commit) {
                if ($change.backup) { Remove-Item -LiteralPath $change.backup -ErrorAction Continue }
            } else {
                if (Test-Path -LiteralPath $change.target -PathType Leaf) { Remove-Item -LiteralPath $change.target }
                if ($change.backup) { [IO.File]::Move($change.backup, $change.target) }
            }
        }
        foreach ($file in @($tempShortcut, $tempManifest, $tempIcon)) {
            if (Test-Path -LiteralPath $file -PathType Leaf) { Remove-Item -LiteralPath $file -ErrorAction Continue }
        }
        foreach ($dir in @($scratch, (Join-Path $root 'scripts'), (Join-Path $root 'runtime'), $root)) {
            if ((Test-Path -LiteralPath $dir -PathType Container) -and -not (Get-ChildItem -LiteralPath $dir -Force)) {
                [IO.Directory]::Delete($dir, $false)
            }
        }
    }
    if ($Uninstall) {
        Write-Host (Get-SetupText 'Status Bar removed. Your chats, settings and diagnostic logs were kept.' '状态栏已卸载。聊天记录、设置和诊断日志均已保留。')
    } else {
        Write-Host (Get-SetupText 'Installation complete.' '安装完成。') -ForegroundColor Green
        Write-Host (Get-SetupText "After your tasks finish, quit ChatGPT completely (including the tray), then open $shortcutName from Start." "等任务结束后，完全退出 ChatGPT（包括系统托盘），从开始菜单打开「$shortcutName」。")
        Write-Host (Get-SetupText 'Pin this shortcut to the taskbar for future launches.' '日常使用时，可以将这个快捷方式固定到任务栏。')
        Write-Host (Get-SetupText 'This shortcut uses a dynamic debug port on 127.0.0.1. Other local programs can access the app through this port.' '此入口会在 127.0.0.1 上动态选择调试端口，同机其他程序仍可通过该端口访问应用。') -ForegroundColor Yellow
    }
}

if ($MyInvocation.InvocationName -eq '.') { return }
$mutex = [Threading.Mutex]::new($false, 'Local\CodexMonitor.Windows.Setup')
$locked = $false
try {
    try { $locked = $mutex.WaitOne(0) } catch [Threading.AbandonedMutexException] { $locked = $true }
    if (-not $locked) { throw 'Another Status Bar setup is running.' }
    $app = $null
    if (-not $Remove) {
        $package = Get-AppxPackage -Name OpenAI.Codex | Sort-Object Version -Descending | Select-Object -First 1
        if ($package) { $app = Join-Path $package.InstallLocation 'app\ChatGPT.exe' }
    }
    Invoke-StatusBarSetup -Programs ([Environment]::GetFolderPath('Programs')) -LocalAppData $env:LOCALAPPDATA -AppPath $app -Uninstall:$Remove
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    Write-Host (Get-SetupText 'Check the package and quit ChatGPT after active tasks finish before retrying.' '请检查安装包，等任务完成并完全退出 ChatGPT 后重试。')
    exit 1
} finally {
    if ($locked) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
