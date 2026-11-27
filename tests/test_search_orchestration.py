import json
import tempfile
import threading
import time
import unittest
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from pydantic import SecretStr

from backend.main import create_app
from backend.models import Base
from backend.settings import Settings

ORIGIN = {"Origin": "http://localhost:3000"}
PASSWORD = "correct-horse-battery-staple"
TERMINAL_STATES = {"COMPLETED", "PARTIAL_SUCCESS", "FAILED", "CANCELLED"}


class FakeEmailSender:
    def __init__(self):
        self.messages: list[tuple[str, str, str]] = []

    def send_verification_code(self, email: str, code: str, purpose: str) -> None:
        self.messages.append((email, code, purpose))


class TripSearchExecutionApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        db_path = Path(self.temp_dir.name) / "searches.sqlite3"
        settings = Settings(
            _env_file=None,
            app_env="test",
            database_url=f"sqlite+pysqlite:///{db_path.as_posix()}",
            auth_secret_key=SecretStr("test-auth-secret-key-that-is-at-least-32"),
            gemini_api_key=SecretStr("test-key"),
        )
        self.settings = settings
        self.email_sender = FakeEmailSender()
        self.app = create_app(settings, email_sender=self.email_sender)
        Base.metadata.create_all(self.app.state.database_engine)
        self.agent_calls: list[str] = []
        self.agent_lock = threading.Lock()
        self.barrier: threading.Barrier | None = None
        self.release_agent = threading.Event()
        self.block_agents = False
        self.fail_categories: set[str] = set()
        self.app.state.agent_factory = self.fake_agent_factory
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.authenticate(self.client, "first@example.test")
        self.addCleanup(self.cleanup)

    def cleanup(self):
        self.client.__exit__(None, None, None)
        self.temp_dir.cleanup()

    def fake_agent_factory(self, enabled_tools: list[str]):
        tool_name = enabled_tools[0]
        category = "flights" if tool_name == "flights_finder" else "hotels"
        with self.agent_lock:
            self.agent_calls.append(category)

        def invoke(_state, config=None):
            if self.barrier is not None:
                self.barrier.wait(timeout=2)
            if self.block_agents:
                self.release_agent.wait(timeout=2)
            search_request = self.search_body()
            request_context = {
                "currency": search_request["budget_currency"],
                "adults": search_request["adults"],
                "children": search_request["children"],
                "rooms": search_request["rooms"],
            }
            if category == "flights":
                request_context.update(
                    {
                        "outbound_date": search_request["departure_date"],
                        "return_date": search_request["return_date"],
                    }
                )
                results = [
                    {
                        "airline": "Verified Air",
                        "price": 125,
                        "currency": "USD",
                        "total_duration": 240,
                        "layovers": [],
                    }
                ]
            else:
                request_context.update(
                    {
                        "check_in_date": search_request["departure_date"],
                        "check_out_date": search_request["return_date"],
                    }
                )
                results = [
                    {
                        "name": "Verified Stay",
                        "currency": "USD",
                        "total_rate": {
                            "extracted_lowest": 600,
                            "extracted_before_taxes_fees": 500,
                        },
                    }
                ]
            content = (
                json.dumps({"error": "Provider error detail must remain private."})
                if category in self.fail_categories
                else json.dumps(
                    {
                        "results": results,
                        "request_context": request_context,
                    }
                )
            )
            return {
                "messages": [
                    HumanMessage(content="search request"),
                    ToolMessage(
                        content=content,
                        tool_call_id=f"{category}-search",
                        name=tool_name,
                    ),
                    AIMessage(content=f"Verified {category} search finished."),
                ]
            }

        agent = SimpleNamespace(graph=Mock())
        agent.graph.invoke.side_effect = invoke
        return agent

    def authenticate(self, client: TestClient, email: str) -> None:
        registered = client.post(
            "/api/v1/auth/register",
            headers=ORIGIN,
            json={
                "full_name": "Trip Tester",
                "email": email,
                "password": PASSWORD,
            },
        )
        if registered.status_code != 202:
            raise AssertionError(registered.text)
        code = next(
            message[1]
            for message in reversed(self.email_sender.messages)
            if message[0] == email and message[2] == "verify_email"
        )
        verified = client.post(
            "/api/v1/auth/verify-email",
            headers=ORIGIN,
            json={"email": email, "code": code},
        )
        if verified.status_code != 200:
            raise AssertionError(verified.text)
        login = client.post(
            "/api/v1/auth/login",
            headers=ORIGIN,
            json={"email": email, "password": PASSWORD},
        )
        if login.status_code != 200:
            raise AssertionError(login.text)

    def mutate_headers(self, client: TestClient | None = None):
        active_client = client or self.client
        return {
            **ORIGIN,
            "X-CSRF-Token": active_client.cookies.get("csrf_token"),
        }

    def search_body(self):
        departure = (date.today() + timedelta(days=14)).isoformat()
        return {
            "origin": "San Francisco",
            "destination": "New York",
            "departure_date": departure,
            "return_date": (date.today() + timedelta(days=18)).isoformat(),
            "trip_type": "round_trip",
            "adults": 2,
            "children": 1,
            "rooms": 1,
            "budget_currency": "USD",
            "requested_categories": ["flights", "hotels"],
        }

    def submit(self, key: str = "trip-search-request-001", client: TestClient | None = None):
        active_client = client or self.client
        return active_client.post(
            "/api/v1/trips/searches",
            headers={
                **self.mutate_headers(active_client),
                "Idempotency-Key": key,
            },
            json=self.search_body(),
        )

    def wait_for_terminal(self, execution_id: str, client: TestClient | None = None):
        active_client = client or self.client
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            response = active_client.get(f"/api/v1/trips/searches/{execution_id}")
            self.assertEqual(response.status_code, 200, response.text)
            body = response.json()
            if body["status"] in TERMINAL_STATES:
                return body
            time.sleep(0.02)
        self.fail("Trip search did not reach a terminal state in time.")

    def test_search_runs_agents_in_parallel_persists_results_and_replays_sse(self):
        self.barrier = threading.Barrier(2)
        created = self.submit()
        self.assertEqual(created.status_code, 202, created.text)
        execution_id = created.json()["id"]
        completed = self.wait_for_terminal(execution_id)

        self.assertEqual(completed["status"], "COMPLETED")
        self.assertEqual(
            {agent["category"] for agent in completed["agents"]},
            {"flights", "hotels"},
        )
        self.assertTrue(all(agent["status"] == "COMPLETED" for agent in completed["agents"]))
        self.assertEqual(
            {
                completed["agents"][0]["results"][0]["airline"],
                completed["agents"][1]["results"][0]["name"],
            },
            {"Verified Air", "Verified Stay"},
        )
        normalized = {
            agent["category"]: agent["normalized_results"]
            for agent in completed["agents"]
        }
        self.assertEqual(normalized["flights"][0]["airline"], "Verified Air")
        self.assertEqual(normalized["flights"][0]["fare"], "125")
        self.assertEqual(normalized["hotels"][0]["name"], "Verified Stay")
        self.assertEqual(normalized["hotels"][0]["provider"], "serpapi")
        self.assertEqual(
            completed["agents"][0]["provider_request_data"]["currency"],
            "USD",
        )
        updated = self.client.put(
            f"/api/v1/trips/searches/{execution_id}/comparison",
            headers=self.mutate_headers(),
            json={
                "selected_flight_result_index": 0,
                "selected_hotel_result_index": 0,
                "target_currency": "USD",
                "budget_assumptions": {},
            },
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        comparison = updated.json()["comparison"]
        self.assertEqual(comparison["selected_flight_result_index"], 0)
        self.assertEqual(comparison["selected_hotel_result_index"], 0)
        self.assertEqual(
            comparison["budget_snapshot"]["known_subtotal"],
            "725",
        )
        self.assertEqual(comparison["budget_snapshot"]["status"], "partial")

        deselected = self.client.put(
            f"/api/v1/trips/searches/{execution_id}/comparison",
            headers=self.mutate_headers(),
            json={
                "selected_flight_result_index": 0,
                "selected_hotel_result_index": None,
                "target_currency": "USD",
                "budget_assumptions": {},
            },
        )
        self.assertEqual(deselected.status_code, 200, deselected.text)
        self.assertEqual(
            deselected.json()["comparison"]["budget_snapshot"]["known_subtotal"],
            "125",
        )

        invalid_selection = self.client.put(
            f"/api/v1/trips/searches/{execution_id}/comparison",
            headers=self.mutate_headers(),
            json={
                "selected_flight_result_index": 99,
                "selected_hotel_result_index": 0,
                "target_currency": "USD",
                "budget_assumptions": {},
            },
        )
        self.assertEqual(invalid_selection.status_code, 422)

        events = self.client.get(f"/api/v1/trips/searches/{execution_id}/events")
        self.assertEqual(events.status_code, 200)
        self.assertIn("event: agent.started", events.text)
        self.assertIn("event: execution.completed", events.text)
        event_ids = [
            int(line[4:])
            for line in events.text.splitlines()
            if line.startswith("id: ")
        ]
        self.assertGreater(len(event_ids), 4)

        replay = self.client.get(
            f"/api/v1/trips/searches/{execution_id}/events",
            headers={"Last-Event-ID": str(event_ids[-2])},
        )
        self.assertEqual(replay.status_code, 200)
        self.assertTrue(
            all(
                line.startswith("id: ") is False
                or int(line[4:]) > event_ids[-2]
                for line in replay.text.splitlines()
                if line.startswith("id: ")
            )
        )

    def test_duplicate_key_returns_existing_execution_and_rejects_changed_request(self):
        created = self.submit()
        execution_id = created.json()["id"]
        duplicate = self.submit()
        self.assertEqual(duplicate.status_code, 202)
        self.assertEqual(duplicate.json()["id"], execution_id)
        self.wait_for_terminal(execution_id)
        self.assertCountEqual(self.agent_calls, ["flights", "hotels"])

        changed_body = self.search_body()
        changed_body["destination"] = "Boston"
        conflict = self.client.post(
            "/api/v1/trips/searches",
            headers={
                **self.mutate_headers(),
                "Idempotency-Key": "trip-search-request-001",
            },
            json=changed_body,
        )
        self.assertEqual(conflict.status_code, 409)

    def test_partial_provider_failure_is_persisted_without_provider_error_details(self):
        self.fail_categories.add("flights")
        created = self.submit()
        completed = self.wait_for_terminal(created.json()["id"])

        self.assertEqual(completed["status"], "PARTIAL_SUCCESS")
        flights = next(agent for agent in completed["agents"] if agent["category"] == "flights")
        hotels = next(agent for agent in completed["agents"] if agent["category"] == "hotels")
        self.assertEqual(flights["status"], "FAILED")
        self.assertEqual(flights["error_code"], "provider_error")
        self.assertNotIn("private", flights["error_message"])
        self.assertEqual(hotels["status"], "COMPLETED")
        comparison = self.client.put(
            f"/api/v1/trips/searches/{completed['id']}/comparison",
            headers=self.mutate_headers(),
            json={
                "selected_flight_result_index": None,
                "selected_hotel_result_index": 0,
                "target_currency": "USD",
                "budget_assumptions": {},
            },
        )
        self.assertEqual(comparison.status_code, 200, comparison.text)
        self.assertEqual(
            comparison.json()["comparison"]["budget_snapshot"]["known_subtotal"],
            "600",
        )

    def test_cancel_is_cooperative_and_execution_endpoints_are_owner_scoped(self):
        created = self.submit()
        execution_id = created.json()["id"]
        self.wait_for_terminal(execution_id)

        other_app = create_app(self.settings, email_sender=self.email_sender)
        other_client = TestClient(other_app)
        with other_client:
            self.authenticate(other_client, "second@example.test")
            self.assertEqual(
                other_client.get(f"/api/v1/trips/searches/{execution_id}").status_code,
                404,
            )
            self.assertEqual(
                other_client.get(
                    f"/api/v1/trips/searches/{execution_id}/events"
                ).status_code,
                404,
            )
            comparison_denied = other_client.put(
                f"/api/v1/trips/searches/{execution_id}/comparison",
                headers=self.mutate_headers(other_client),
                json={
                    "selected_flight_result_index": 0,
                    "selected_hotel_result_index": 0,
                    "target_currency": "USD",
                    "budget_assumptions": {},
                },
            )
            self.assertEqual(comparison_denied.status_code, 404)
            cancel_denied = other_client.post(
                f"/api/v1/trips/searches/{execution_id}/cancel",
                headers=self.mutate_headers(other_client),
            )
            self.assertEqual(cancel_denied.status_code, 404)

        self.release_agent.clear()
        self.block_agents = True
        self.agent_calls.clear()
        created_again = self.submit("trip-search-request-002")
        second_id = created_again.json()["id"]
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            current = self.client.get(f"/api/v1/trips/searches/{second_id}").json()
            if any(agent["status"] == "RUNNING" for agent in current["agents"]):
                break
            time.sleep(0.01)
        cancel = self.client.post(
            f"/api/v1/trips/searches/{second_id}/cancel",
            headers=self.mutate_headers(),
        )
        self.assertEqual(cancel.status_code, 200)
        self.release_agent.set()
        cancelled = self.wait_for_terminal(second_id)
        self.assertEqual(cancelled["status"], "CANCELLED")
        self.block_agents = False


if __name__ == "__main__":
    unittest.main()
