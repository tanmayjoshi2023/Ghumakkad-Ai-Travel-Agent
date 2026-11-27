import os
import unittest
from uuid import uuid4
from unittest.mock import patch

from agents.observability import (
    PROVIDER_STATUS_MAX_AGE_SECONDS,
    metrics_snapshot,
    recent_provider_statuses,
    record_api_call,
)


class ObservabilityTests(unittest.TestCase):
    def test_metrics_count_calls_and_estimate_configured_token_cost(self):
        before = metrics_snapshot().get("gemini", {})
        with patch.dict(
            os.environ,
            {
                "GEMINI_INPUT_USD_PER_1M_TOKENS": "2",
                "GEMINI_OUTPUT_USD_PER_1M_TOKENS": "3",
            },
            clear=True,
        ):
            record_api_call(
                "gemini",
                success=True,
                duration_seconds=0.25,
                input_tokens=10,
                output_tokens=5,
            )

        after = metrics_snapshot()["gemini"]
        self.assertEqual(after["calls"] - before.get("calls", 0), 1)
        self.assertEqual(after["input_tokens"] - before.get("input_tokens", 0), 10)
        self.assertEqual(after["output_tokens"] - before.get("output_tokens", 0), 5)
        self.assertAlmostEqual(
            after["estimated_cost_usd"] - before.get("estimated_cost_usd", 0),
            0.000035,
        )

    def test_geoapify_call_cost_can_be_configured(self):
        before = metrics_snapshot().get("geoapify", {})
        with patch.dict(os.environ, {"GEOAPIFY_USD_PER_REQUEST": "0.002"}, clear=True):
            record_api_call("geoapify", success=True, duration_seconds=0.1, status_code=200)

        after = metrics_snapshot()["geoapify"]
        self.assertEqual(after["calls"] - before.get("calls", 0), 1)
        self.assertAlmostEqual(
            after["estimated_cost_usd"] - before.get("estimated_cost_usd", 0),
            0.002,
        )

    def test_recent_provider_status_uses_latest_call_and_expires_to_unknown(self):
        provider = f"health-cache-test-{uuid4()}"
        with patch("agents.observability.time.monotonic", return_value=100.0):
            self.assertEqual(recent_provider_statuses([provider])[provider], "unknown")
            record_api_call(provider, success=False, duration_seconds=0.1, status_code=503)

        with patch("agents.observability.time.monotonic", return_value=101.0):
            self.assertEqual(recent_provider_statuses([provider])[provider], "not_ready")
            record_api_call(provider, success=True, duration_seconds=0.1, status_code=200)

        with patch("agents.observability.time.monotonic", return_value=102.0):
            self.assertEqual(recent_provider_statuses([provider])[provider], "ready")

        with patch(
            "agents.observability.time.monotonic",
            return_value=102.0 + PROVIDER_STATUS_MAX_AGE_SECONDS + 1,
        ):
            self.assertEqual(recent_provider_statuses([provider])[provider], "unknown")


if __name__ == "__main__":
    unittest.main()
