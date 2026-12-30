"""Windows launcher integration with an isolated loopback renderer."""

import http.server
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
SRC = SCRIPTS.parent / "src"

# A standalone windowless test app owns the listener itself, so the live PID,
# executable path, command line and loopback binding checks all run unmocked.
TEST_APP = r"""
using System;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Threading;
class TestApp {
    static void Main(string[] args) {
        Directory.SetCurrentDirectory(AppDomain.CurrentDomain.BaseDirectory);
        if (args.Length != 2 || args[0] != "--remote-debugging-address=127.0.0.1") return;
        int port = int.Parse(args[1].Split('=')[1]);
        var server = new TcpListener(IPAddress.Loopback, port);
        server.Start();
        File.AppendAllText("launches", port + "\n");
        DateTime until = DateTime.UtcNow.AddSeconds(90);
        while (!File.Exists("stop") && DateTime.UtcNow < until) {
            if (!server.Pending()) { Thread.Sleep(20); continue; }
            using (var peer = server.AcceptTcpClient())
            using (var stream = peer.GetStream()) {
                peer.ReceiveTimeout = 3000;
                var input = new StreamReader(stream);
                if (input.ReadLine() != "GET /json HTTP/1.1") continue;
                while (!String.IsNullOrEmpty(input.ReadLine())) {}
                string body = "[{\"type\":\"page\",\"url\":\"app://-/index.html\","
                    + "\"webSocketDebuggerUrl\":\"ws://127.0.0.1:" + port + "/devtools/page/test\"}]";
                var data = System.Text.Encoding.ASCII.GetBytes(
                    "HTTP/1.1 200 OK\r\nContent-Length: " + body.Length + "\r\n\r\n" + body);
                stream.Write(data, 0, data.Length);
            }
        }
        server.Stop();
        File.WriteAllText("app-done", "");
    }
}
"""

# Exercise the real injector loop, including its status file. Substitute the
# renderer and disable quota lookup so no desktop, account or transcript is used.
TEST_INJECTOR = """
from pathlib import Path
import sys

sys.path.insert(0, {scripts!r})
import context_token_injector as injector

root = Path(__file__).parent

if "--owner-pid" in sys.argv and sys.argv[sys.argv.index("--owner-pid") + 1] == "2147483647":
    # Simulate the old worker finishing its last polling interval on restart.
    import time
    (root / "stale").touch()
    deadline = time.monotonic() + 6
    while time.monotonic() < deadline and not (root / "stop").exists():
        time.sleep(0.05)
    sys.exit(0)

class Page:
    def __init__(self, url, *, owner_pid=None):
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
        self.server.requested.touch()
        body = json.dumps([{
            "type": "page", "url": "app://-/index.html", "title": "Codex",
            "webSocketDebuggerUrl": f"ws://127.0.0.1:{self.server.server_port}/devtools/page/test",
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
        self.server.requested = self.root / "requested"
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

    def launch(self, app, *, automatic=False, attach=True):
        env = dict(os.environ, LOCALAPPDATA=str(self.root), USERPROFILE=str(self.root),
                   NO_PROXY="127.0.0.1,localhost", PYTHONDONTWRITEBYTECODE="1")
        pythonw = Path(os.environ.get("MONITOR_TEST_PYTHONW", Path(sys.executable).with_name("pythonw.exe")))
        return subprocess.run([
            "powershell.exe", "-NoProfile", "-NonInteractive", "-File", self.launcher,
            "-AppPath", app,
            *([] if automatic else ["-Port", str(self.server.server_port)]),
            *(["-AttachOnly"] if attach else []),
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

    def test_automatic_launch_and_reattach_use_same_trusted_listener(self):
        compiler = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
        app = self.root / "MockComposer.exe"
        source = self.root / "test.cs"
        source.write_text(TEST_APP, encoding="ascii")
        subprocess.run([compiler, "/nologo", "/target:winexe", f"/out:{app}", source], cwd=self.root,
                       check=True, timeout=20, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        state = self.root / "CodexMonitor"
        state.mkdir()
        old = state / "composer-12345.status"
        old.write_text("2147483647 stopped\n")
        custom = state / "composer-12346.status"
        custom.write_text("user data\n")
        try:
            result = self.launch(app.resolve(), automatic=True, attach=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            port = int((self.root / "launches").read_text().strip())
            self.assertIn(port, range(1024, 65536))
            self.assertIn(f"attached on port {port}".encode(), result.stdout)
            self.assertFalse(old.exists())
            self.assertEqual(custom.read_text(), "user data\n")
            self.assertIn("attached", (state / f"composer-{port}.status").read_text())
            second = self.launch(app.resolve(), automatic=True)
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertIn(f"attached on port {port}".encode(), second.stdout)
            self.assertEqual((self.root / "started").read_text(), "1")
            self.assertEqual((self.root / "launches").read_text(), f"{port}\n")
        finally:
            (self.root / "stop").touch()
            deadline = time.monotonic() + 5
            while (self.root / "launches").exists() and time.monotonic() < deadline:
                if (self.root / "app-done").exists():
                    break
                time.sleep(0.05)

    def test_rejects_another_port_owner(self):
        result = self.launch(Path(os.environ["SystemRoot"]) / "System32" / "hostname.exe")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"loopback", result.stderr)
        self.assertFalse((self.root / "started").exists())
        self.assertFalse(self.server.requested.exists())

    def test_automatic_attach_rejects_mismatched_pid_and_unsafe_address(self):
        # Same executable as the test HTTP server, but a different PID. The
        # declared command line alone is insufficient proof of ownership.
        for address in ("127.0.0.1", "0.0.0.0"):
            with self.subTest(address=address), subprocess.Popen([
                sys.executable, "-I", "-B", "-c", "import sys; sys.stdin.read()",
                f"--remote-debugging-port={self.server.server_port}",
                f"--remote-debugging-address={address}",
            ], cwd=self.root, stdin=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW) as claimant:
                try:
                    result = self.launch(sys.executable, automatic=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(b"loopback", result.stderr)
                    self.assertFalse(self.server.requested.exists())
                    self.assertFalse((self.root / "started").exists())
                finally:
                    claimant.communicate(timeout=5)

    def test_restart_waits_for_previous_owner_worker(self):
        port = str(self.server.server_port)
        state = self.root / "CodexMonitor" / f"composer-{port}.status"
        state.parent.mkdir()
        with subprocess.Popen([
            sys.executable, "-B", (self.root / "context_token_injector.py").resolve(),
            "--composer-only", "--port", port, "--owner-pid", "2147483647",
        ], cwd=self.root, creationflags=subprocess.CREATE_NO_WINDOW) as previous:
            deadline = time.monotonic() + 5
            while not (self.root / "stale").exists() and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertTrue((self.root / "stale").exists())
            state.write_text(f"{previous.pid} attached\n", encoding="ascii")
            result = self.launch(sys.executable)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(b"attached", result.stdout)
            self.assertTrue((self.root / "mounted").exists(), "Reused the old renderer worker")
            self.assertNotEqual(state.read_text().split()[0], str(previous.pid))

    def test_unwritable_diagnostic_log_does_not_prevent_launch(self):
        launcher = runpy.run_path(str(SCRIPTS / "launch_composer_monitor.pyw"))
        (self.root / "CodexMonitor" / "launcher.log").mkdir(parents=True)
        with patch.dict(os.environ, LOCALAPPDATA=str(self.root)), patch("subprocess.run") as launch:
            launch.return_value = subprocess.CompletedProcess([], 0, b"status bar attached")
            self.assertEqual(launcher["main"](), 0)
            launch.assert_called_once()


if __name__ == "__main__":
    unittest.main()
