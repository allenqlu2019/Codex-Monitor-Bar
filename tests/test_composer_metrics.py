import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import composer_metrics


def event(kind, **fields):
    return {"type": "event_msg", "payload": {"type": kind, **fields}}


def usage(output):
    return event("token_count", info={
        "last_token_usage": {"input_tokens": 45000},
        "total_token_usage": {"output_tokens": output, "input_tokens": 100000, "cached_input_tokens": 98000},
        "model_context_window": 100000,
    })


class ComposerMetricsTests(unittest.TestCase):
    def setUp(self):
        # Keep arithmetic fixtures stable when the real model catalog or prices change.
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "fixture.json"
        path.write_text(json.dumps({
            "currency": "USD", "tokens_per_unit": 1_000_000,
            "long_context": {"above_input_tokens": 272000, "multipliers": {
                "input": 2, "cached_input": 2, "output": 1.5}},
            "models": {
                "gpt-6.2-sol": {"input": 2, "cached_input": 0.1, "output": 10},
                "gpt-6.3-astra": {"input": 8, "cached_input": 0.4, "output": 40},
            },
        }), encoding="utf-8")
        env = patch.dict(os.environ, {"CODEX_MONITOR_PRICING": str(path)})
        env.start()
        self.addCleanup(env.stop)

    def read(self, rows):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "session.jsonl"
            path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
            return composer_metrics.session_metrics(path)

    def test_output_delta_uses_union_of_model_windows(self):
        data = self.read([
            usage(100),
            event("task_started", turn_id="current"),
            event("item_completed", turn_id="current", item={"type": "Reasoning"},
                  started_at_ms=1000, completed_at_ms=2000),
            event("item_completed", turn_id="current", item={"type": "AgentMessage"},
                  started_at_ms=1500, completed_at_ms=3000),
            event("item_completed", turn_id="current", item={"type": "CommandExecution"},
                  started_at_ms=3000, completed_at_ms=8000),
            usage(350),
        ])
        self.assertEqual(data, {"tps": 125.0, "total": 100350, "cache": 98.0, "context": 45.0,
                                "contextUsedTokens": 45000, "contextWindow": 100000, "model": None,
                                "cost": {"usd": None, "partial": True}})

    def test_new_turn_without_usage_retains_only_context_and_cache(self):
        data = self.read([usage(100), event("task_started", turn_id="new")])
        self.assertEqual(data, {"tps": None, "total": 100100, "cache": 98.0, "context": 45.0,
                                "contextUsedTokens": 45000, "contextWindow": 100000, "model": None,
                                "cost": {"usd": None, "partial": True}})

    def test_model_switch_does_not_relabel_previous_request(self):
        start, model = model_turn("b", "gpt-6.2-sol")
        start["payload"]["model_context_window"] = 200000
        rows = [*model_turn("a", "gpt-6.3-astra"), usage(10), start, model, usage(10)]
        data = self.read(rows)
        self.assertEqual(data["model"], "gpt-6.2-sol")
        self.assertEqual(data["contextWindow"], 200000)
        self.assertIsNone(data["contextUsedTokens"])
        self.assertIsNone(data["context"])
        self.assertEqual(data["total"], 100010)
        # Some notifications omit the window already given by task_started.
        next_usage = usage(20)
        del next_usage["payload"]["info"]["model_context_window"]
        data = self.read([*rows, next_usage])
        self.assertEqual(data["contextUsedTokens"], 45000)
        self.assertEqual(data["context"], 22.5)

    def test_invalid_cache_and_model_are_not_displayed(self):
        for model in ("<untrusted>", "x" * 129, ["invalid"], "bad\ud800"):
            data = self.read([*model_turn("a", model), request_usage((20, 21, 5), (20, 21, 5))])
            self.assertIsNone(data["model"])
            self.assertIsNone(data["cache"])
            self.assertIsNone(data["contextWindow"])
            self.assertIsNone(data["context"])
            self.assertEqual(data["total"], 25)

    def test_replayed_start_does_not_reset_turn_clock(self):
        start = event("task_started", turn_id="a")
        elapsed = event("item_completed", turn_id="a", item={"type": "AgentMessage"},
                        started_at_ms=1000, completed_at_ms=2000)
        data = self.read([usage(25), start, elapsed, usage(50), start, usage(65)])
        self.assertEqual(data["tps"], 40.0)

    def test_cost_uses_model_and_request_context_and_ignores_repeated_counts(self):
        short = request_usage((272000, 270000, 1000), (272000, 270000, 1000))
        long = request_usage((572000, 560000, 3000), (300000, 290000, 2000))
        data = self.read([*model_turn("sol", "gpt-6.2-sol"), short, short,
                          *model_turn("astra", "gpt-6.3-astra"), short, long])
        self.assertAlmostEqual(data["cost"]["usd"], 0.553)
        self.assertFalse(data["cost"]["partial"])

    def test_cost_matches_turn_even_when_model_events_arrive_out_of_order(self):
        a, model_a = model_turn("a", "gpt-6.2-sol")
        b, model_b = model_turn("b", "gpt-6.3-astra")
        first = request_usage((1000, 500, 40), (1000, 500, 40))
        second = request_usage((2000, 1000, 80), (1000, 500, 40))
        data = self.read([a, model_a, model_b, first, b, model_a, second])
        self.assertEqual(data["model"], "gpt-6.3-astra")
        self.assertAlmostEqual(data["cost"]["usd"], 0.00725)
        self.assertFalse(data["cost"]["partial"])

    def test_cost_marks_unknown_models_and_usage_gaps_as_partial(self):
        data = self.read([
            *model_turn("unknown", "unlisted-model"), request_usage((1000, 500, 40), (1000, 500, 40)),
            *model_turn("sol", "gpt-6.2-sol"), request_usage((5000, 1000, 80), (1000, 500, 40)),
            request_usage((6000, 1500, 120), (1000, 500, 40)),
            event("task_started", turn_id="no-model"), request_usage((7000, 2000, 160), (1000, 500, 40)),
        ])
        self.assertAlmostEqual(data["cost"]["usd"], 0.00145)
        self.assertTrue(data["cost"]["partial"])

    def test_cost_extends_an_active_log_and_rebuilds_on_switch(self):
        first = request_usage((1000, 500, 40), (1000, 500, 40))
        second = request_usage((2000, 1000, 80), (1000, 500, 40))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "current.jsonl"
            rows = [*model_turn("sol", "gpt-6.2-sol"), first]
            path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
            reader = composer_metrics.SessionMetrics()
            self.assertAlmostEqual(reader.read(path)["cost"]["usd"], 0.00145)
            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(second) + "\n")
            self.assertAlmostEqual(reader.read(path)["cost"]["usd"], 0.00290)
            empty = Path(folder) / "empty.jsonl"
            empty.touch()
            self.assertIsNone(reader.read(empty)["cost"]["usd"])
            self.assertAlmostEqual(reader.read(path)["cost"]["usd"], 0.00290)

    def test_replaying_older_usage_does_not_double_count_cost(self):
        a = request_usage((1000, 500, 40), (1000, 500, 40))
        b = request_usage((2000, 1000, 80), (1000, 500, 40))
        data = self.read([*model_turn("a", "gpt-6.2-sol"), a, b, a, b])
        self.assertEqual(data["total"], 2080)
        self.assertAlmostEqual(data["cost"]["usd"], 0.00290)
        self.assertTrue(data["cost"]["partial"])

    def test_rewrite_preserving_quota_suffix_rebuilds_metrics(self):
        a = request_usage((1000, 400, 40), (1000, 400, 40))
        b = request_usage((2000, 800, 80), (1000, 400, 40))
        b["payload"]["rate_limits"] = {"metadata": "z" * 512}
        rows = [*model_turn("a", "gpt-6.2-sol"), a, b]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "rewrite.jsonl"
            reader = composer_metrics.SessionMetrics()
            path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
            self.assertEqual(reader.read(path)["total"], 2080)
            b["payload"]["info"] = a["payload"]["info"]
            path.write_text("".join(json.dumps(row) + "\n" for row in [*rows, {}]), encoding="utf-8")
            self.assertEqual(reader.read(path), composer_metrics.session_metrics(path))

    def test_read_error_discards_partial_batch_before_retry(self):
        rows = [*model_turn("a", "gpt-6.2-sol"), request_usage((1000, 500, 40), (1000, 500, 40))]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "retry.jsonl"
            reader = composer_metrics.SessionMetrics()
            path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
            reader.read(path)
            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(request_usage((2000, 1000, 80), (1000, 500, 40))) + "\n")
            original = composer_metrics._events

            def failing_read(handle, size):
                yield from original(handle, size)
                raise OSError("interrupted")

            with patch.object(composer_metrics, "_events", failing_read), self.assertRaises(OSError):
                reader.read(path)
            path.write_text("".join(json.dumps(row) + "\n" for row in [*rows, {}]), encoding="utf-8")
            self.assertEqual(reader.read(path), composer_metrics.session_metrics(path))

    def test_total_prefers_recorded_conversation_total(self):
        row = usage(100)
        row["payload"]["info"]["total_token_usage"]["total_tokens"] = 101234
        self.assertEqual(self.read([row])["total"], 101234)

    def test_quota_uses_duration_and_reports_remaining(self):
        result = {
            "rateLimits": {"primary": {"windowDurationMins": 300, "usedPercent": 99}},
            "rateLimitsByLimitId": {"codex": {
                "primary": {"windowDurationMins": 10080, "usedPercent": 83},
                "secondary": {"windowDurationMins": 300, "usedPercent": 84, "resetsAt": 1800000000},
            }},
        }
        self.assertEqual(composer_metrics.parse_quota(result), {
            "fiveHour": {"remaining": 16, "resetsAt": 1800000000},
            "weekly": {"remaining": 17, "resetsAt": None},
        })

    def test_malformed_quota_reply_is_distinct_from_no_quota(self):
        def response(result):
            return composer_metrics._receive_quota([json.dumps({"id": 2, "result": result})])

        self.assertIsNone(response({}))
        self.assertIsNone(response({"rateLimits": "bad"}))
        self.assertEqual(response({"rateLimits": {"primary": None, "secondary": None}}), {})


class PricingTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.price = Path(folder.name) / "自定义费率.json"
        env = patch.dict(os.environ, {"CODEX_MONITOR_PRICING": str(self.price)})
        env.start()
        self.addCleanup(env.stop)
        self.table = {
            "currency": "USD", "tokens_per_unit": 1000,
            "long_context": {"above_input_tokens": 1000, "multipliers": {
                "input": 2, "cached_input": 4, "output": 3}},
            "models": {"custom": {"input": 1, "cached_input": 0.5, "output": 2}},
        }
        self.save_table()
        self.path = Path(folder.name) / "session.jsonl"
        rows = [*model_turn("a", "custom"),
                request_usage((1000, 500, 40), (1000, 500, 40)),
                request_usage((2500, 1500, 80), (1500, 1000, 40))]
        self.path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        self.reader = composer_metrics.SessionMetrics()

    def save_table(self):
        self.price.write_text(json.dumps(self.table), encoding="utf-8-sig")

    def test_reprice_idle_log_on_same_length_file_replacement(self):
        # Exactly at the threshold costs 0.83, above it costs 3.24.
        self.assertAlmostEqual(self.reader.read(self.path)["cost"]["usd"], 4.07)
        with patch.object(composer_metrics, "_load_pricing", side_effect=AssertionError("reread")):
            self.assertFalse(self.reader.pricing_changed())
            self.reader.read(self.path)
        before = self.price.stat()
        self.table["models"]["custom"]["input"] = 3
        new = self.price.with_suffix(".new")
        new.write_text(json.dumps(self.table), encoding="utf-8-sig")
        os.utime(new, ns=(before.st_atime_ns, before.st_mtime_ns))
        new.replace(self.price)
        self.assertTrue(self.reader.pricing_changed())
        self.assertAlmostEqual(self.reader.read(self.path)["cost"]["usd"], 7.07)
        self.assertFalse(self.reader.pricing_changed())
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(request_usage((3500, 2000, 120), (1000, 500, 40))) + "\n")
        self.assertAlmostEqual(self.reader.read(self.path)["cost"]["usd"], 8.90)

    def test_bad_files_clear_old_estimates_and_recover_without_log_changes(self):
        expected = self.reader.read(self.path)
        for bad in (b"{", b"[]", b"\xff", b'{"currency":"USD","currency":"USD"}', None):
            with self.subTest(bad=bad):
                if bad is None:
                    self.price.unlink()
                else:
                    self.price.write_bytes(bad)
                self.assertTrue(self.reader.pricing_changed())
                self.assertEqual(self.reader.read(self.path), {**expected, "cost": {"usd": None, "partial": True}})
                self.assertFalse(self.reader.pricing_changed())
                self.save_table()
                self.assertEqual(self.reader.read(self.path), expected)

    def test_reject_invalid_rates_and_rules_without_fallback_to_builtin_table(self):
        shipped = composer_metrics._load_pricing(composer_metrics._DEFAULT_PRICING)
        self.assertIsNotNone(shipped)
        model = next(iter(shipped.rates))
        text = self.path.read_text(encoding="utf-8").replace("custom", model)
        self.path.write_text(text, encoding="utf-8")
        self.table["models"][model] = self.table["models"].pop("custom")
        for node, key, values in (
            (self.table, "tokens_per_unit", [0, -1, 1.5, True]),
            (self.table, "currency", ["EUR"]),
            (self.table["long_context"], "above_input_tokens", [-1, False, None]),
            (self.table["long_context"]["multipliers"], "input", [-1, 0, "2"]),
            (self.table["models"][model], "output",
             [-1, float("nan"), float("inf"), 1e308, 10**400, False, "2", None]),
        ):
            for value in values:
                with self.subTest(key=key, value=value), patch.dict(node, {key: value}):
                    self.save_table()
                    result = composer_metrics.session_metrics(self.path)
                    self.assertIsNone(result["cost"]["usd"])
                    self.assertEqual(result["total"], 2580)
        del os.environ["CODEX_MONITOR_PRICING"]
        self.assertIsNotNone(self.reader.read(self.path)["cost"]["usd"])
        os.environ["CODEX_MONITOR_PRICING"] = "pricing.json"
        self.assertTrue(self.reader.pricing_changed())
        self.assertIsNone(self.reader.read(self.path)["cost"]["usd"])

    def test_transient_read_failure_retries_even_with_unchanged_file_metadata(self):
        self.assertIsNotNone(self.reader.read(self.path)["cost"]["usd"])
        self.table["models"]["custom"]["input"] = 10
        self.save_table()
        with patch.object(composer_metrics, "_load_pricing", side_effect=PermissionError):
            self.assertIsNone(self.reader.read(self.path)["cost"]["usd"])
        self.assertTrue(self.reader.pricing_changed())
        self.assertAlmostEqual(self.reader.read(self.path)["cost"]["usd"], 17.57)


def model_turn(turn_id, model):
    return [event("task_started", turn_id=turn_id),
            {"type": "turn_context", "payload": {"turn_id": turn_id, "model": model}}]


def request_usage(total, last):
    fields = ("input_tokens", "cached_input_tokens", "output_tokens")
    return event("token_count", info={"total_token_usage": dict(zip(fields, total)),
                                     "last_token_usage": dict(zip(fields, last))})


if __name__ == "__main__":
    unittest.main()
