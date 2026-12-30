import json
import os
import random
import socket
import struct
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import composer_metrics as m
import context_token_injector as injector
from test_composer_metrics import event, usage


def encode(*rows):
    return b"".join(json.dumps(row).encode() + b"\n" for row in rows)


class IncrementalTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name) / "test.jsonl"
        self.reader = m.SessionMetrics()

    def test_partial_line_resume_and_no_history_reread(self):
        data = encode(usage(11))
        self.file.write_bytes(encode(usage(10)) + data[:27])
        self.assertEqual(self.reader.read(self.file)["total"], 100010)
        with self.file.open("ab") as f:
            f.write(data[27:])
        with patch.object(m, "_event", wraps=m._event) as parse:
            self.assertEqual(self.reader.read(self.file)["total"], 100011)
            self.assertNotIn(encode(usage(10)).strip(), [c.args[0] for c in parse.call_args_list])
            parse.reset_mock()
            self.reader.read(self.file)
            parse.assert_not_called()

    def test_truncation_replacement_and_file_switch(self):
        self.file.write_bytes(encode(usage(1), usage(2)))
        self.reader.read(self.file)
        self.file.write_bytes(encode(usage(34)))
        self.assertEqual(self.reader.read(self.file)["total"], 100034)
        self.file.write_bytes(encode(event("task_started",turn_id="fresh")) + b"{}\n"*90)
        self.assertIsNone(self.reader.read(self.file)["total"])
        other = self.file.with_name("other.jsonl")
        other.write_bytes(encode(usage(12)))
        self.assertEqual(self.reader.read(other)["total"], 100012)

    def test_malformed_or_large_records(self):
        self.file.write_bytes(encode(usage(7)) + b"x"*2000000 + b"\n\xff\n" +
                              encode(event("token_count", info={"total_token_usage":"bad"})))
        self.assertEqual(self.reader.read(self.file)["total"], 100007)

    def test_clock_handles_out_of_order_overlapping_and_duplicate_windows(self):
        rng = random.Random(12)
        expected = set()
        for _ in range(120):
            start = rng.randrange(1, 1000)
            end = start + rng.randrange(1, 100)
            self.reader._add_window(start, end)
            expected.update(range(start, end))
            self.assertEqual(self.reader._elapsed, len(expected))

    def test_task_start_resets_speed_and_skips_unrelated_completions(self):
        self.file.write_bytes(encode(usage(20)))
        self.reader.read(self.file)
        for row in [event("task_started", turn_id="new"),
                    event("item_completed", turn_id="old", item={"type":"Reasoning"},
                          started_at_ms=1, completed_at_ms=9000),
                    event("item_completed", turn_id="new", item={"type":"AgentMessage"},
                          started_at_ms=1000, completed_at_ms=2000),
                    usage(50)]:
            with self.file.open("ab") as f:
                f.write(encode(row))
            result = self.reader.read(self.file)
            self.assertEqual(result, m.session_metrics(self.file))
        self.assertEqual(result["tps"], 30)

    def test_bad_quota_and_expiry(self):
        self.assertEqual(m.parse_quota({"rateLimits":{"primary":{
            "windowDurationMins":300, "usedPercent":float("inf")}}}), {})
        self.assertIsNone(m._receive_quota(["no", "[]", '{"id":2,"error":"no"}']))
        with patch.object(m, "find_cli", return_value=None):
            quota = m.QuotaSource()
        self.addCleanup(quota.close)
        quota.updated = time.monotonic()
        quota.value = {"fiveHour":{"remaining":40,"resetsAt":1},
                       "weekly":{"remaining":50,"resetsAt":None}}
        self.assertEqual(list(quota.poll()), ["weekly"])
        quota.updated -= 301
        self.assertFalse(quota.poll())

    def test_session_id_suffix_no_substring_and_v7_shortcut(self):
        thread = "019e4e4a-3dea-7f34-9594-111111111111"
        folder = self.file.parent
        day = folder / time.strftime("%Y/%m/%d",time.localtime(int("019e4e4a3dea",16)/1000))
        day.mkdir(parents=True)
        file = day / ("rollout-test-" + thread + ".jsonl")
        file.touch()
        with patch.object(Path, "rglob", side_effect=AssertionError("unexpected scan")):
            self.assertEqual(injector.composer_session([str(folder)], thread), file)
            self.assertIsNone(injector.composer_session([str(folder)], thread[:12]))
        other = file.rename(folder / ("rollout-" + thread + "-old.jsonl"))
        self.assertIsNone(injector.composer_session([str(folder)], thread))
        archive = other.rename(folder / (thread + ".jsonl"))
        self.assertEqual(injector.composer_session([str(folder)], thread), archive)


class ComposerInjectionTests(unittest.TestCase):
    thread = "019e4e4a-3dea-7f34-9594-111111111111"
    other = "019e4e4a-3dea-7f34-9594-222222222222"

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        day = time.strftime("%Y/%m/%d", time.localtime(int("019e4e4a3dea", 16) / 1000))
        self.file = self.root / day / ("rollout-test-" + self.thread + ".jsonl")
        self.file.parent.mkdir(parents=True)
        with patch.object(m, "find_cli", return_value=None):
            self.worker = injector.ComposerInjection([str(self.root)])
        self.addCleanup(self.worker.quota.close)
        self.worker.quota.value = {"fiveHour": {"remaining": 80, "resetsAt": None}}
        self.worker.quota.updated = time.monotonic()
        self.active = self.thread

    def evaluate(self, expression):
        if expression.startswith("window.__codexMonitorComposerStatus?.state"):
            return {"version": self.worker.VERSION, "activeThreadId": self.active}
        prefix = "window.__codexMonitorComposerStatus?.update?.("
        self.assertTrue(expression.startswith(prefix))
        return json.loads(expression[len(prefix):].removesuffix(") ?? null"))

    def refresh(self, expected):
        payload = self.worker.inject(self)
        self.assertEqual(payload["quota"]["fiveHour"]["remaining"], 80)
        self.assertEqual(payload["sessionState"], expected)
        return payload["metrics"]

    def test_version_matches_renderer(self):
        self.assertIn(f"const version = {self.worker.VERSION};", self.worker.script)

    def test_late_log_and_usage_found_next_poll_without_full_scan(self):
        self.assertEqual(self.refresh("awaiting-log"), {})
        with patch.object(Path, "rglob", side_effect=AssertionError("unexpected full scan")):
            self.assertEqual(self.refresh("awaiting-log"), {})
            self.file.write_bytes(encode({"type": "turn_context", "payload": {"model": "example"}}))
            self.refresh("awaiting-usage")
            with self.file.open("ab") as f:
                f.write(encode(usage(37)))
            self.active = "local:" + self.thread.upper()
            values = self.refresh("ready")
            self.assertEqual(values["total"], 100037)
            self.assertEqual(values["model"], "example")
            self.assertEqual(values["contextUsedTokens"], 45000)
            self.assertEqual(values["contextWindow"], 100000)
            with patch.object(self.worker.reader, "read", side_effect=AssertionError("unchanged log")):
                self.assertEqual(self.refresh("ready"), values)

    def test_switch_never_uses_a_previous_or_unrelated_log(self):
        self.file.write_bytes(encode(usage(77)))
        self.assertEqual(self.refresh("ready")["total"], 100077)
        self.active = self.other
        self.assertEqual(self.refresh("awaiting-log"), {})
        for invalid in (None, [self.thread], self.thread[:12], "remote:" + self.thread):
            self.active = invalid
            self.assertEqual(self.refresh("no-thread"), {})
        self.active = self.thread
        self.assertEqual(self.refresh("ready")["total"], 100077)

    def test_changed_pricing_refreshes_metrics_without_appended_events(self):
        self.file.write_bytes(encode(usage(7)))
        self.refresh("ready")
        reader = self.worker.reader
        with (patch.object(reader, "pricing_changed", return_value=True),
              patch.object(reader, "read", wraps=reader.read) as read):
            self.refresh("ready")
            read.assert_called_once_with(self.file)

    def test_read_and_lookup_errors_recover_and_archive_move_keeps_identity(self):
        self.file.write_bytes(encode(usage(19)))
        with patch.object(injector, "composer_session", side_effect=PermissionError):
            self.assertEqual(self.refresh("unavailable"), {})
        with patch.object(self.worker.reader, "read", side_effect=PermissionError):
            self.assertEqual(self.refresh("unavailable"), {})
        self.assertEqual(self.refresh("ready")["total"], 100019)
        self.file.rename(self.root / (self.thread + ".jsonl"))
        self.assertEqual(self.refresh("awaiting-log"), {})
        self.assertEqual(self.refresh("ready")["total"], 100019)


class TransportTests(unittest.TestCase):
    def test_invalid_arguments_stop_before_connecting(self):
        with patch.object(injector, "devtools_targets") as targets, patch.object(sys, "stderr"):
            for key, value in (("--port", "0"), ("--port", "65536"), ("--interval", "nan"),
                               ("--interval", "-1"), ("--interval", "0"), ("--owner-pid", "-1")):
                with self.subTest(key=key, value=value), self.assertRaises(SystemExit) as ex:
                    injector.main([key, value])
                self.assertEqual(ex.exception.code, 2)
            targets.assert_not_called()

    def test_malformed_results_raise_recoverable_errors(self):
        client = injector.CDPClient.__new__(injector.CDPClient)
        client.next_id = 1
        client.timeout = 1
        with patch.object(client, "_send_json"), patch.object(client, "_recv_json", side_effect=[
            {"id": 1, "result": [0]}, {"id": 2, "result": {"result": [0]}}
        ]):
            for _ in range(2):
                with self.assertRaises(injector.CDPError):
                    client.evaluate("0")

    @unittest.skipUnless(sys.platform == "win32", "Windows worker lifetime")
    def test_transient_disconnect_recovers_until_owner_exits(self):
        target = {"type": "page", "url": "app://-/index.html",
                  "webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/page/main"}
        with (patch.object(injector, "owner_alive", side_effect=[True, True, True, False]),
              patch.object(injector, "devtools_targets", side_effect=[injector.CDPError("reload"), [target]]) as targets,
              patch.object(injector, "CDPClient") as client,
              patch.object(injector, "ComposerInjection") as composer,
              patch.object(injector.time, "sleep"), patch.object(sys, "stderr", None)):
            self.assertEqual(injector.main(["--owner-pid", "1234", "--quiet", "--composer-only"]), 0)
            self.assertEqual(targets.call_args_list, [call(9222, 1234), call(9222, 1234)])
            client.assert_called_once_with(target["webSocketDebuggerUrl"], owner_pid=1234)
            composer.return_value.inject.assert_called_once()
            client.return_value.close.assert_called_once()
            composer.return_value.quota.close.assert_called_once()

    def test_only_expected_host_port_and_renderer(self):
        self.assertTrue(injector.local_debugger_url("ws://127.0.0.1:9222/devtools/page/1",9222))
        self.assertTrue(injector.local_debugger_url("ws://localhost:9222/devtools/page/AB-CD",9222))
        for bad in ("ws://localhost:9333/devtools/page/abc", "ws://example.org:9222/devtools/page/abc",
                    "ws://[", None, "ws://localhost:9222/devtools/page/a\nb",
                    "ws://user@localhost:9222/devtools/page/abc", "ws://@localhost:9222/devtools/page/abc",
                    "ws://localhost:9222/devtools/browser/abc", "ws://localhost:9222/devtools/page/abc?x",
                    "ws://localhost:9222/devtools/page/ab%2Fc", "ws://localhost:9222/devtools/page/../x"):
            self.assertFalse(injector.local_debugger_url(bad, 9222), bad)
        for url in ("app://other/index.html","app://-/index.html.bad", "https://example.org/",
                    "app://codex/other", "app://codex/index.html.bad"):
            self.assertFalse(injector.is_codex_renderer_target({"title":"ChatGPT","url":url}))

    @unittest.skipUnless(sys.platform == "win32", "Windows IP Helper")
    def test_windows_verifies_a_real_isolated_listener_and_connected_peer(self):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            address = listener.getsockname()
            port, owner = address[1], os.getpid()
            injector.check_devtools_owner(port, owner)
            with patch.object(socket, "create_connection") as connect:
                with self.assertRaises(injector.CDPError):
                    injector.devtools_targets(port, owner + 1)
                with self.assertRaises(injector.CDPError):
                    injector.CDPClient(f"ws://127.0.0.1:{port}/devtools/page/test", owner_pid=owner + 1)
                connect.assert_not_called()
            with socket.create_connection(address, timeout=2) as client, listener.accept()[0]:
                injector.check_devtools_owner(port, owner, client)
                listener.close()
                with self.assertRaises(injector.CDPError):
                    injector.check_devtools_owner(port, owner, client)

    @unittest.skipUnless(sys.platform == "win32", "Windows IP Helper")
    def test_port_replacement_during_connect_blocks_http_and_websocket_before_sending(self):
        address = socket.inet_aton("127.0.0.1")
        listener = (2, address, b"\0" * 4, 0, 1234)
        wrong_peer = (5, address, address, 60000, 4567)
        rows = [[listener], [listener, wrong_peer]]
        with (patch.object(injector, "_windows_devtools_rows", side_effect=rows),
              patch.object(injector.http.client, "HTTPConnection") as connection):
            conn = connection.return_value
            conn.sock.getsockname.return_value = ("127.0.0.1", 60000)
            with self.assertRaises(injector.CDPError):
                injector.devtools_targets(9222, 1234)
            conn.connect.assert_called_once()
            conn.request.assert_not_called()
            conn.close.assert_called_once()
        with (patch.object(injector, "_windows_devtools_rows", side_effect=rows),
              patch.object(socket, "create_connection") as connect):
            sock = connect.return_value
            sock.getsockname.return_value = ("127.0.0.1", 60000)
            with self.assertRaises(injector.CDPError):
                injector.CDPClient("ws://127.0.0.1:9222/devtools/page/test", owner_pid=1234)
            sock.sendall.assert_not_called()
            sock.close.assert_called_once()

    @unittest.skipUnless(sys.platform == "win32", "Windows IP Helper")
    def test_missing_or_public_listener_and_owner_lookup_failure_block_discovery(self):
        loopback = socket.inet_aton("127.0.0.1")
        wildcard = (2, b"\0" * 4, b"\0" * 4, 0, 1234)
        local = (2, loopback, b"\0" * 4, 0, 1234)
        with (patch.object(injector, "_windows_devtools_rows", side_effect=[
            [], [wildcard], [local, wildcard], OSError("lookup failed")
        ]), patch.object(injector.http.client, "HTTPConnection") as connection):
            for _ in range(4):
                with self.assertRaises(injector.CDPError):
                    injector.devtools_targets(9222, 1234)
            connection.assert_not_called()

    def test_redirect_not_followed(self):
        with patch.object(injector.http.client, "HTTPConnection") as connection:
            response = connection.return_value.getresponse.return_value
            response.status = 302
            with self.assertRaises(injector.CDPError):
                injector.devtools_targets(9222)
            response.read.assert_not_called()
            connection.return_value.close.assert_called_once()

    def test_frame_bounds(self):
        a, b = socket.socketpair()
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        b.sendall(b"\x81\x7f"+struct.pack("!Q",injector.MAX_CDP_BYTES+1))
        with self.assertRaises(injector.CDPError):
            injector.read_websocket_frame(a)


if __name__ == "__main__":
    unittest.main()
