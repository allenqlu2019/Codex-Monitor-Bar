"""Exercise the real installer in temporary directories, including the ZIP payload."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SETUP_TEST = r"""
param([string]$Root, [string]$Package)
$ErrorActionPreference = 'Stop'
$local = Join-Path $Root 'Local App Data'
$programs = Join-Path $Root '开始菜单'
$store = Join-Path $Root 'store'
$app = Join-Path $store 'ChatGPT.exe'
$resources = Join-Path $store 'resources'
[IO.Directory]::CreateDirectory($resources) | Out-Null
[IO.Directory]::CreateDirectory($programs) | Out-Null
[IO.File]::WriteAllText($app, 'fake store app - never executed')
[IO.File]::WriteAllText((Join-Path $resources 'icon-chatgpt.ico'), 'test fixture')
$original = Join-Path $programs 'ChatGPT.lnk'
[IO.File]::WriteAllText($original,'user owned')
$setup = Join-Path $Package 'scripts\install_windows.ps1'
. $setup
$opts = @{Programs=$programs; LocalAppData=$local; AppPath=$app}
$installed=Join-Path $local 'CodexMonitor\bar'
$link=Join-Path $programs 'ChatGPT · Status Bar.lnk'
$js=Join-Path $installed 'scripts\composer_status.js'
$rates=Join-Path $installed 'scripts\pricing.json'
$packageRates=Join-Path $Package 'src\pricing.json'
try { Invoke-StatusBarSetup @opts } catch {
    Write-Host $_.ScriptStackTrace
    Write-Host $_.InvocationInfo.PositionMessage
    throw
}
if (-not (Test-Path -LiteralPath $js)) {throw 'Missing status bar'}
if (-not (Test-Path -LiteralPath $rates) -or
    (Get-FileHash -LiteralPath $rates).Hash -ne (Get-FileHash -LiteralPath $packageRates).Hash) {
    throw 'Missing or different pricing data'
}
$lnk=[CodexMonitor.DesktopShortcut]::Read($link)
if ($lnk.Arguments -ne ('-B "'+(Join-Path $installed 'scripts\launch_composer_monitor.pyw')+'"')) {throw 'Shortcut arguments mismatch'}
if (-not (Test-Path -LiteralPath $lnk.TargetPath)) {throw 'Missing interpreter'}
if ((Test-Path -LiteralPath (Join-Path $Package 'runtime')) -and $lnk.TargetPath -ne [IO.Path]::GetFullPath((Join-Path $installed 'runtime\pythonw.exe'))) {throw 'Expected bundled runtime'}
if (Test-Path -LiteralPath (Join-Path $installed 'scripts\install_composer_shortcut.ps1')) {throw 'Local customizations copied'}
# Exercise the renamed installed layout, including the isolated embedded interpreter.
$verify=Join-Path $Root 'check-installed.py'
@'
import os, socket, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import context_token_injector as injector
import composer_metrics as metrics
assert metrics._DEFAULT_PRICING.samefile(Path(sys.argv[1]) / "pricing.json")
assert metrics._load_pricing(metrics._DEFAULT_PRICING).rates
with socket.socket() as listener:
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    injector.check_devtools_owner(listener.getsockname()[1], os.getpid())
'@ | Set-Content -LiteralPath $verify -Encoding Ascii
$console = Join-Path (Split-Path -Parent $lnk.TargetPath) 'python.exe'
& $console -I -B -S $verify (Join-Path $installed 'scripts')
if ($LASTEXITCODE -ne 0) {throw 'Installed pricing or listener ownership check failed'}
$before=(Get-FileHash -LiteralPath $js).Hash
Invoke-StatusBarSetup @opts
if ((Get-FileHash -LiteralPath $js).Hash -ne $before) {throw 'Reinstall was not idempotent'}
# Missing configuration in an update cannot silently remove the previous table.
$rateBytes = [IO.File]::ReadAllBytes($packageRates)
[IO.File]::Delete($packageRates)
$failed=$false
try { Invoke-StatusBarSetup @opts } catch { $failed=$true } finally { [IO.File]::WriteAllBytes($packageRates,$rateBytes) }
if (-not $failed -or (Get-FileHash -LiteralPath $rates).Hash -ne (Get-FileHash -LiteralPath $packageRates).Hash) {
    throw 'Update without pricing data replaced the installed rates'
}
# An invalid replacement should fail the installed runtime's import test, then roll back.
$bad = Join-Path $Package 'src\context_token_injector.py'
$oldBytes = [IO.File]::ReadAllBytes($bad)
$installedBad = Join-Path $installed 'scripts\context_token_injector.py'
$oldHash = (Get-FileHash -LiteralPath $installedBad).Hash
[IO.File]::WriteAllText($bad, 'raise SystemExit(1)')
$failed=$false
try { Invoke-StatusBarSetup @opts } catch { $failed=$true } finally { [IO.File]::WriteAllBytes($bad, $oldBytes) }
if (-not $failed -or (Get-FileHash -LiteralPath $installedBad).Hash -ne $oldHash) {throw 'Rollback failed'}
$extra = Join-Path $installed 'my own file.txt'
[IO.File]::WriteAllText($extra, 'keep')
[IO.File]::AppendAllText($js, '// custom edit')
$failed=$false
try { Invoke-StatusBarSetup @opts } catch { $failed=$true }
if (-not $failed) {throw 'Overwrote a modified file'}
Invoke-StatusBarSetup @opts -Uninstall
if ((Test-Path -LiteralPath $link) -or (Test-Path -LiteralPath $installedBad) -or (Test-Path -LiteralPath $rates)) {
    throw 'Failed to remove managed files'
}
if (-not (Test-Path -LiteralPath $extra) -or -not (Test-Path -LiteralPath $js)) {throw 'Removed a changed file'}
if ([IO.File]::ReadAllText($original) -ne 'user owned') {throw 'Touched original shortcut'}
if (Test-Path -LiteralPath (Join-Path $installed 'runtime\python.exe')) {throw 'Runtime not removed'}
"""


@unittest.skipUnless(sys.platform == "win32", "Windows installer")
class WindowsInstallationTests(unittest.TestCase):
    def test_setup_update_rollback_uninstall(self):
        with tempfile.TemporaryDirectory(prefix="中文 setup ") as tmp:
            root = Path(tmp)
            release = os.environ.get("MONITOR_TEST_ZIP")
            if release:
                with zipfile.ZipFile(release) as z:
                    if any(".." in p.parts or p.is_absolute() for p in map(Path, z.namelist())):
                        self.fail("Unexpected archive path")
                    z.extractall(root)
                package, = root.iterdir()
            else:
                package = root / "source copy"
                package.mkdir()
                for name in ("LICENSE", "Install.cmd", "Uninstall.cmd"):
                    shutil.copy(ROOT / name, package)
                shutil.copytree(ROOT / "scripts", package / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
                shutil.copytree(ROOT / "src", package / "src", ignore=shutil.ignore_patterns("__pycache__"))
            case = root / "install-test.ps1"
            case.write_text(SETUP_TEST, encoding="utf-8-sig")
            env = os.environ.copy()
            env["PSMODULEPATH"] = str(Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/Modules")
            p = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                "-File", str(case), str(root), str(package)], timeout=100,
                               cwd=root, env=env, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
            self.assertEqual(p.returncode, 0, (p.stdout + p.stderr).decode("oem", "replace"))


if __name__ == "__main__":
    unittest.main()
