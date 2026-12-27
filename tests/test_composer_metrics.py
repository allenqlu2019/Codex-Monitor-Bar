import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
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
        self.assertEqual(data, {"tps": 125.0, "total": 100350, "cache": 98.0, "context": 45.0})

    def test_new_turn_without_usage_retains_only_context_and_cache(self):
        data = self.read([usage(100), event("task_started", turn_id="new")])
        self.assertEqual(data, {"tps": None, "total": 100100, "cache": 98.0, "context": 45.0})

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


if __name__ == "__main__":
    unittest.main()
