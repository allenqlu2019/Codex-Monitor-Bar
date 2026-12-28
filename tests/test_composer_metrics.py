import json
import sys
import tempfile
import unittest
from pathlib import Path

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
                                "cost": {"usd": None, "partial": True}})

    def test_new_turn_without_usage_retains_only_context_and_cache(self):
        data = self.read([usage(100), event("task_started", turn_id="new")])
        self.assertEqual(data, {"tps": None, "total": 100100, "cache": 98.0, "context": 45.0,
                                "cost": {"usd": None, "partial": True}})

    def test_cost_uses_model_and_request_context_and_ignores_repeated_counts(self):
        short = request_usage((272000, 270000, 1000), (272000, 270000, 1000))
        long = request_usage((572000, 560000, 3000), (300000, 290000, 2000))
        data = self.read([*model_turn("sol", "gpt-6.2-sol"), short, short,
                          *model_turn("astra", "gpt-6.3-astra"), short, long])
        self.assertAlmostEqual(data["cost"]["usd"], 0.553)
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


def model_turn(turn_id, model):
    return [event("task_started", turn_id=turn_id),
            {"type": "turn_context", "payload": {"turn_id": turn_id, "model": model}}]


def request_usage(total, last):
    fields = ("input_tokens", "cached_input_tokens", "output_tokens")
    return event("token_count", info={"total_token_usage": dict(zip(fields, total)),
                                     "last_token_usage": dict(zip(fields, last))})


if __name__ == "__main__":
    unittest.main()
