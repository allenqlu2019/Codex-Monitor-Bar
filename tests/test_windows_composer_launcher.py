"""Windows launcher integration with an isolated loopback renderer."""

import http.server
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
SRC = SCRIPTS.parent / "src"

# Exercise the real injector loop, including its status file. Substitute the
# renderer and disable quota lookup so no desktop, account or transcript is used.
TEST_INJECTOR = """
from pathlib import Path
import sys

sys.path.insert(0, {scripts!r})
import context_token_injector as injector

root = Path(__file__).parent

class Page:
    def __init__(self, url):
        self.attempts = 0
        self.state = None

    def evaluate(self, expression):
        if (root / "stop").exists():
            raise SystemExit(0)
        if expression.startswith("window.__codexMonitorComposerStatus?.state?.()"):
            return self.state
        if "codex-monitor-composer-status" in expression and expression.endswith("(null)"):
            self.state = dict(version=injector.ComposerInjection.VERSION, activeThreadId=None)
            return self.state
        if not expression.startswith("window.__codexMonitorComposerStatus?.update?.("):
            raise AssertionError("Unexpected compositor call")
        self.attempts += 1
        attached = self.attempts >= 2
        if attached:
            (root / "mounted").touch()
        return dict(ok=True, attached=attached, visible=attached, clipped=False)

    def close(self):
        pass

injector.CDPClient = Page
injector.composer_metrics.find_cli = lambda: None
with (root / "started").open("a") as starts:
    starts.write("1")
try:
    sys.exit(injector.main())
finally:
    (root / "done").touch()
"""


class Targets(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/json":
            self.send_error(404)
            return
        body = json.dumps([{
            "type": "page", "url": "app://-/index.html", "title": "Codex",
            "webSocketDebuggerUrl": f"ws://127.0.0.1:{self.server.server_port}/page",
        }]).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


@unittest.skipUnless(sys.platform == "win32", "Windows PowerShell launcher")
class WindowsComposerLauncherTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="composer launcher ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.launcher = shutil.copy(SCRIPTS / "start_composer_monitor.ps1", self.root)
        (self.root / "context_token_injector.py").write_text(
            TEST_INJECTOR.format(scripts=str(SRC)), encoding="utf-8")
        self.server = http.server.HTTPServer(("127.0.0.1", 0), Targets)
        self.addCleanup(self.server.server_close)
        thread = threading.Thread(target=self.server.serve_forever)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.stop_injector)

    def stop_injector(self):
        (self.root / "stop").touch()
        if (self.root / "started").exists():
            deadline = time.monotonic() + 8
            while not (self.root / "done").exists() and time.monotonic() < deadline:
                time.sleep(0.1)
            self.assertTrue((self.root / "done").exists(), "Test injector did not exit")

    def launch(self, app):
        env = dict(os.environ, LOCALAPPDATA=str(self.root), USERPROFILE=str(self.root),
                   NO_PROXY="127.0.0.1,localhost", PYTHONDONTWRITEBYTECODE="1")
        pythonw = Path(os.environ.get("MONITOR_TEST_PYTHONW", Path(sys.executable).with_name("pythonw.exe")))
        return subprocess.run([
            "powershell.exe", "-NoProfile", "-NonInteractive", "-File", self.launcher,
            "-AppPath", app, "-Port", str(self.server.server_port), "-AttachOnly",
            "-PythonPath", pythonw if pythonw.is_file() else sys.executable,
        ], env=env, cwd=self.root, capture_output=True, timeout=65,
            creationflags=subprocess.CREATE_NO_WINDOW)

    def test_waits_until_second_render_is_attached(self):
        result = self.launch(sys.executable)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"attached", result.stdout)
        self.assertTrue((self.root / "mounted").exists())
        # Clicking the same pin again should reuse the windowless worker.
        second = self.launch(sys.executable)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn(b"attached", second.stdout)
        self.assertEqual((self.root / "started").read_text(), "1")

    def test_rejects_another_port_owner(self):
        result = self.launch(Path(os.environ["SystemRoot"]) / "System32" / "hostname.exe")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"loopback", result.stderr)
        self.assertFalse((self.root / "started").exists())


if __name__ == "__main__":
    unittest.main()
