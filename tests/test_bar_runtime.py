import json
import random
import socket
import struct
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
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


class TransportTests(unittest.TestCase):
    def test_only_expected_host_port_and_renderer(self):
        self.assertTrue(injector.local_debugger_url("ws://127.0.0.1:9222/devtools/page/1",9222))
        for bad in ("ws://localhost:9333/page","ws://example.org:9222/","ws://[",None,
                    "ws://localhost:9222/a\nb","ws://user@localhost:9222/"):
            self.assertFalse(injector.local_debugger_url(bad,9222))
        for url in ("app://other/index.html","app://-/index.html.bad", "https://example.org/"):
            self.assertFalse(injector.is_codex_renderer_target({"title":"ChatGPT","url":url}))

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
