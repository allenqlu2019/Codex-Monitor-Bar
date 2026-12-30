"""Open Codex from a Windows shortcut without creating a console window."""

from datetime import datetime
import os
from pathlib import Path
import subprocess
import sys


def main():
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    script = Path(__file__).with_name("start_composer_monitor.ps1").resolve()
    mode = "-AttachOnly" if sys.argv[1:] == ["--attach-only"] else "-Activate"
    log = Path(os.environ["LOCALAPPDATA"]) / "CodexMonitor" / "launcher.log"

    def record(message):
        try:
            log.parent.mkdir(parents=True, exist_ok=True)
            if log.exists() and log.stat().st_size > 128 * 1024:
                log.replace(log.with_suffix(".previous.log"))
            with log.open("a", encoding="utf-8") as stream:
                stream.write(f"{datetime.now().isoformat(timespec='seconds')} {mode} {message}\n")
        except OSError:
            # A locked log or simultaneous rotation must not block the shortcut.
            pass

    record("Starting Codex Monitor.")
    try:
        env = os.environ.copy()
        env["PSMODULEPATH"] = str(powershell.parent / "Modules")
        result = subprocess.run(
            [str(powershell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script),
             mode, "-PythonPath", sys.executable],
            creationflags=subprocess.CREATE_NO_WINDOW,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=90,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        record(f"Launcher failed: {type(error).__name__}")
        return 1
    output = result.stdout.decode("oem", errors="replace")
    # Do not persist PowerShell tracebacks or local file paths.
    message = "Launch failed. Check the Store installation and local port."
    for marker, summary in (
        ("already open without port", "Quit ChatGPT including the tray and use the status bar shortcut."),
        ("Another copy of Codex Monitor", "A different monitor installation is active."),
        ("Previous status bar worker", "Previous monitor is still exiting. Retry in a few seconds."),
        ("not a loopback-only listener", "Debug port owner or address mismatch."),
        ("Waiting for a visible composer", "Waiting for a visible composer."),
        ("status bar clipped", "Composer status bar clipped."),
        ("status bar attached", "Composer status bar attached."),
    ):
        if marker in output:
            message = summary
            break
    record(f"exit={result.returncode} {message}")
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
