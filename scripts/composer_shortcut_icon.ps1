function Sync-ComposerShortcutIcon([string]$AppPath, [string]$Destination) {
    # Store package directories contain the version number. Keep the shortcut
    # icon independent of that directory, even between update and next launch.
    $resources = Join-Path (Split-Path -Parent $AppPath) 'resources'
    $theme = Get-ItemProperty -LiteralPath 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize' -ErrorAction SilentlyContinue
    $variant = if ($theme.SystemUsesLightTheme -eq 0) { 'dark' } else { 'light' }
    foreach ($name in @("chatgpt-app-$variant.ico", 'icon-chatgpt.ico')) {
        $source = Join-Path $resources $name
        if (-not (Test-Path -LiteralPath $source -PathType Leaf)) { continue }
        if ((Test-Path -LiteralPath $Destination) -and
            (Get-FileHash -LiteralPath $source).Hash -eq (Get-FileHash -LiteralPath $Destination).Hash) {
            return
        }
        Copy-Item -LiteralPath $source -Destination $Destination -Force
        return
    }
    if (-not (Test-Path -LiteralPath $Destination)) { throw 'No ChatGPT icon found.' }
}
