import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import Mock
from uuid import UUID

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from pydantic import SecretStr

from backend.main import create_app
from backend.itinerary import ItineraryDraft, ItineraryDraftActivity, ItineraryDraftDay
from backend.models import (
    Base,
    SavedTripComparison,
    TripSearchAgentRun,
    TripSearchExecution,
    User,
)
from backend.settings import Settings
from backend.places import PlaceResult, PlacesSearchService

ORIGIN = {"Origin": "http://localhost:3000"}
PASSWORD = "correct-horse-battery-staple"


class FakeEmailSender:
    def __init__(self):
        self.messages: list[tuple[str, str, str]] = []

    def send_verification_code(self, email: str, code: str, purpose: str) -> None:
        self.messages.append((email, code, purpose))


class FakePlacesProvider:
    def search(self, kind, latitude, longitude, radius_meters, limit):
        return [
            PlaceResult(
                kind=kind,
                provider_place_id=f"verified-{kind}",
                name=f"Verified {kind.title()}",
                address="Provider address",
                latitude=latitude,
                longitude=longitude,
            )
        ]


class FakeItineraryGenerator:
    def generate(self, context):
        return ItineraryDraft(
            days=[
                ItineraryDraftDay(
                    activities=[
                        ItineraryDraftActivity(
                            kind="restaurant",
                            title="Model-provided venue name must not win",
                            description="Suggested meal",
                            place_id="verified-restaurant",
                        )
                    ]
                ),
                ItineraryDraftDay(
                    activities=[
                        ItineraryDraftActivity(
                            kind="attraction",
                            title="Model-provided attraction name must not win",
                            place_id="verified-attraction",
                        ),
                        ItineraryDraftActivity(
                            kind="activity",
                            title="Explore the local neighborhood",
                            description="Flexible suggestion",
                        ),
                    ]
                ),
            ]
        )


class SavedTripApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        db_path = Path(self.temp_dir.name) / "trips.sqlite3"
        settings = Settings(
            _env_file=None,
            app_env="test",
            database_url=f"sqlite+pysqlite:///{db_path.as_posix()}",
            auth_secret_key=SecretStr("test-auth-secret-key-that-is-at-least-32"),
            gemini_api_key=SecretStr("test-key"),
            geoapify_api_key=None,
        )
        self.email_sender = FakeEmailSender()
        self.app = create_app(settings, email_sender=self.email_sender)
        Base.metadata.create_all(self.app.state.database_engine)
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.authenticate(self.client, "first@example.test")
        self.addCleanup(self.cleanup)

    def cleanup(self):
        self.client.__exit__(None, None, None)
        self.temp_dir.cleanup()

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

    def trip_body(self):
        departure = (date.today() + timedelta(days=14)).isoformat()
        return {
            "origin": "San Francisco",
            "destination": "New York",
            "departure_date": departure,
            "return_date": (date.today() + timedelta(days=18)).isoformat(),
            "trip_type": "round_trip",
            "requested_categories": ["flights"],
        }

    def test_saved_trip_crud_is_scoped_to_its_owner(self):
        body = self.trip_body()
        created = self.client.post(
            "/api/v1/trips",
            headers=self.mutate_headers(),
            json=body,
        )
        self.assertEqual(created.status_code, 201)
        trip = created.json()
        self.assertEqual(trip["title"], "San Francisco to New York")
        self.assertEqual(
            self.client.get("/api/v1/trips").json()[0]["id"],
            trip["id"],
        )

        other_client = TestClient(self.app)
        with other_client:
            self.authenticate(other_client, "second@example.test")
            self.assertEqual(other_client.get("/api/v1/trips").json(), [])
            denied = other_client.delete(
                f"/api/v1/trips/{trip['id']}",
                headers=self.mutate_headers(other_client),
            )
        self.assertEqual(denied.status_code, 404)

        deleted = self.client.delete(
            f"/api/v1/trips/{trip['id']}",
            headers=self.mutate_headers(),
        )
        self.assertEqual(deleted.status_code, 204)
        self.assertEqual(self.client.get("/api/v1/trips").json(), [])

    def test_plan_records_actual_search_outcomes_without_provider_error_text(self):
        tool_message = ToolMessage(
            content=json.dumps(
                {
                    "results": [{"name": "Verified flight"}],
                    "request_context": {"currency": "USD", "adults": 1},
                }
            ),
            tool_call_id="flight-search",
            name="flights_finder",
        )
        agent = Mock()
        agent.graph.invoke.return_value = {
            "messages": [
                HumanMessage(content="flight request"),
                tool_message,
                AIMessage(content="A verified flight result is available."),
            ]
        }
        self.app.state.agent_factory = lambda _tools: agent

        planned = self.client.post(
            "/api/v1/trips/plan",
            json=self.trip_body(),
        )
        self.assertEqual(planned.status_code, 200)
        self.assertEqual(
            planned.json()["search_outcomes"][0]["provider_context"],
            {"currency": "USD", "adults": 1},
        )

        history = self.client.get("/api/v1/trips/search-history")
        self.assertEqual(history.status_code, 200)
        self.assertEqual(
            history.json()[0]["category"],
            "flights",
        )
        self.assertEqual(history.json()[0]["status"], "success")
        self.assertEqual(history.json()[0]["result_count"], 1)
        self.assertNotIn("destination", history.json()[0])

    def test_mutating_saved_trip_requires_csrf(self):
        response = self.client.post(
            "/api/v1/trips",
            headers=ORIGIN,
            json=self.trip_body(),
        )
        self.assertEqual(response.status_code, 403)

    def test_saved_trip_title_is_trimmed_and_cannot_be_blank(self):
        body = self.trip_body()
        body["title"] = "  Weekend away  "
        created = self.client.post(
            "/api/v1/trips",
            headers=self.mutate_headers(),
            json=body,
        )
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.json()["title"], "Weekend away")

        body["title"] = "   "
        rejected = self.client.post(
            "/api/v1/trips",
            headers=self.mutate_headers(),
            json=body,
        )
        self.assertEqual(rejected.status_code, 422)

    def test_bus_and_place_search_report_unavailable_without_provider_configuration(self):
        body = self.trip_body()
        body["destination_latitude"] = 40.7128
        body["destination_longitude"] = -74.0060
        saved = self.client.post(
            "/api/v1/trips",
            headers=self.mutate_headers(),
            json=body,
        )
        trip_id = saved.json()["id"]

        buses = self.client.post(
            f"/api/v1/trips/{trip_id}/buses/search",
            headers=self.mutate_headers(),
            json={},
        )
        self.assertEqual(buses.status_code, 200, buses.text)
        self.assertEqual(buses.json()["status"], "unavailable")
        self.assertEqual(buses.json()["results"], [])

        places = self.client.post(
            f"/api/v1/trips/{trip_id}/places/search",
            headers=self.mutate_headers(),
            json={
                "kind": "restaurant",
                "latitude": 40.7128,
                "longitude": -74.0060,
            },
        )
        self.assertEqual(places.status_code, 200, places.text)
        self.assertEqual(places.json()["status"], "unavailable")
        self.assertEqual(places.json()["results"], [])

    def test_saved_trip_comparison_is_restored_after_source_search_removal(self):
        body = self.trip_body()
        body["requested_categories"] = ["flights", "hotels"]
        saved = self.client.post(
            "/api/v1/trips",
            headers=self.mutate_headers(),
            json=body,
        )
        self.assertEqual(saved.status_code, 201)
        trip_id = saved.json()["id"]
        with self.app.state.session_factory() as db:
            user = db.query(User).filter_by(email="first@example.test").one()
            execution = TripSearchExecution(
                user_id=user.id,
                idempotency_key_hash="a" * 64,
                request_fingerprint="b" * 64,
                request_data=body,
                status="COMPLETED",
            )
            db.add(execution)
            db.flush()
            db.add_all(
                [
                    TripSearchAgentRun(
                        execution_id=execution.id,
                        category="flights",
                        status="COMPLETED",
                        results=[
                            {
                                "airline": "Verified Air",
                                "price": 250,
                                "currency": "USD",
                            }
                        ],
                        provider_request_data={"currency": "USD"},
                    ),
                    TripSearchAgentRun(
                        execution_id=execution.id,
                        category="hotels",
                        status="COMPLETED",
                        results=[
                            {
                                "name": "Verified Hotel",
                                "rate_per_night": {"extracted_lowest": 125},
                            }
                        ],
                        provider_request_data={"currency": "USD"},
                    ),
                ]
            )
            db.commit()
            execution_id = str(execution.id)

        payload = {
            "execution_id": execution_id,
            "expected_version": 0,
            "selected_flight_result_index": 0,
            "selected_hotel_result_index": 0,
            "target_currency": "USD",
            "budget_assumptions": {},
        }
        saved_selection = self.client.put(
            f"/api/v1/trips/{trip_id}/comparison",
            headers=self.mutate_headers(),
            json=payload,
        )
        self.assertEqual(saved_selection.status_code, 200, saved_selection.text)
        comparison = saved_selection.json()
        self.assertEqual(comparison["version"], 1)
        self.assertEqual(
            comparison["flight_result"]["normalized"]["airline"],
            "Verified Air",
        )
        self.assertEqual(
            comparison["hotel_result"]["provider_result"]["name"],
            "Verified Hotel",
        )

        with self.app.state.session_factory() as db:
            execution = db.get(TripSearchExecution, UUID(execution_id))
            db.delete(execution)
            db.commit()

        reopened = self.client.get(f"/api/v1/trips/{trip_id}")
        self.assertEqual(reopened.status_code, 200, reopened.text)
        restored = reopened.json()["comparison"]
        self.assertIsNone(restored["source_execution_id"])
        self.assertFalse(restored["source_search_available"])
        self.assertTrue(restored["historical_snapshot"])
        self.assertEqual(
            restored["flight_result"]["normalized"]["airline"],
            "Verified Air",
        )
        self.assertEqual(restored["version"], 1)

    def test_saved_trip_comparison_uses_optimistic_version_and_owner_checks(self):
        body = self.trip_body()
        body["requested_categories"] = ["flights"]
        saved = self.client.post(
            "/api/v1/trips",
            headers=self.mutate_headers(),
            json=body,
        )
        trip_id = saved.json()["id"]
        with self.app.state.session_factory() as db:
            user = db.query(User).filter_by(email="first@example.test").one()
            execution = TripSearchExecution(
                user_id=user.id,
                idempotency_key_hash="c" * 64,
                request_fingerprint="d" * 64,
                request_data=body,
                status="COMPLETED",
            )
            db.add(execution)
            db.flush()
            db.add(
                TripSearchAgentRun(
                    execution_id=execution.id,
                    category="flights",
                    status="COMPLETED",
                    results=[{"airline": "Verified Air", "price": 250, "currency": "USD"}],
                    provider_request_data={"currency": "USD"},
                )
            )
            db.commit()
            execution_id = str(execution.id)

        payload = {
            "execution_id": execution_id,
            "expected_version": 0,
            "selected_flight_result_index": 0,
            "selected_hotel_result_index": None,
            "target_currency": "USD",
            "budget_assumptions": {},
        }
        first_save = self.client.put(
            f"/api/v1/trips/{trip_id}/comparison",
            headers=self.mutate_headers(),
            json=payload,
        )
        self.assertEqual(first_save.status_code, 200, first_save.text)
        stale_save = self.client.put(
            f"/api/v1/trips/{trip_id}/comparison",
            headers=self.mutate_headers(),
            json=payload,
        )
        self.assertEqual(stale_save.status_code, 409)

        other_client = TestClient(self.app)
        with other_client:
            self.authenticate(other_client, "second@example.test")
            denied = other_client.get(f"/api/v1/trips/{trip_id}")
        self.assertEqual(denied.status_code, 404)

        with self.app.state.session_factory() as db:
            comparison = (
                db.query(SavedTripComparison)
                .filter_by(saved_trip_id=UUID(trip_id))
                .one()
            )
            self.assertEqual(comparison.version, 1)

    def test_itinerary_generation_editing_export_and_ownership(self):
        body = self.trip_body()
        body["destination_latitude"] = 40.7128
        body["destination_longitude"] = -74.0060
        saved = self.client.post(
            "/api/v1/trips",
            headers=self.mutate_headers(),
            json=body,
        )
        self.assertEqual(saved.status_code, 201, saved.text)
        trip_id = saved.json()["id"]
        self.app.state.itinerary_generator = FakeItineraryGenerator()
        self.app.state.places_search_service = PlacesSearchService(FakePlacesProvider())

        generated = self.client.post(
            f"/api/v1/trips/{trip_id}/itineraries",
            headers=self.mutate_headers(),
            json={"radius_meters": 5000, "place_limit": 12},
        )
        self.assertEqual(generated.status_code, 201, generated.text)
        itinerary = generated.json()
        self.assertEqual(itinerary["version"], 1)
        day_one = itinerary["itinerary_data"]["days"][0]
        self.assertEqual(
            day_one["activities"][0]["title"],
            "Verified Restaurant",
        )
        self.assertEqual(
            day_one["activities"][0]["source"],
            "provider_verified",
        )
        self.assertEqual(
            itinerary["itinerary_data"]["discovery"]["restaurants"][0]["rating"],
            None,
        )

        edited_days = itinerary["itinerary_data"]["days"]
        edited_days[0]["activities"].append(
            {
                "id": "manual-activity-1",
                "position": 1,
                "kind": "activity",
                "title": "Visit a market",
                "description": "User-added idea",
                "place_id": None,
                "source": "user_added",
                "suggested_time": None,
            }
        )
        edited = self.client.put(
            f"/api/v1/trips/{trip_id}/itineraries/{itinerary['id']}",
            headers=self.mutate_headers(),
            json={"expected_version": 1, "days": edited_days},
        )
        self.assertEqual(edited.status_code, 200, edited.text)
        self.assertEqual(edited.json()["version"], 2)
        self.assertEqual(
            edited.json()["itinerary_data"]["days"][0]["activities"][1]["title"],
            "Visit a market",
        )
        conflict = self.client.put(
            f"/api/v1/trips/{trip_id}/itineraries/{itinerary['id']}",
            headers=self.mutate_headers(),
            json={"expected_version": 1, "days": edited_days},
        )
        self.assertEqual(conflict.status_code, 409)
        regenerated = self.client.post(
            f"/api/v1/trips/{trip_id}/itineraries/{itinerary['id']}/days/0/regenerate",
            headers=self.mutate_headers(),
            json={"expected_version": 2},
        )
        self.assertEqual(regenerated.status_code, 200, regenerated.text)
        self.assertEqual(regenerated.json()["version"], 3)
        self.assertEqual(
            regenerated.json()["itinerary_data"]["days"][0]["activities"][0]["title"],
            "Verified Restaurant",
        )

        exported = self.client.get(
            f"/api/v1/trips/{trip_id}/itineraries/{itinerary['id']}/pdf"
        )
        self.assertEqual(exported.status_code, 200)
        self.assertEqual(exported.headers["content-type"], "application/pdf")
        self.assertTrue(exported.content.startswith(b"%PDF-1.4"))

        other_client = TestClient(self.app)
        with other_client:
            self.authenticate(other_client, "second@example.test")
            denied = other_client.get(
                f"/api/v1/trips/{trip_id}/itineraries/{itinerary['id']}"
            )
            denied_edit = other_client.put(
                f"/api/v1/trips/{trip_id}/itineraries/{itinerary['id']}",
                headers=self.mutate_headers(other_client),
                json={
                    "expected_version": 3,
                    "days": regenerated.json()["itinerary_data"]["days"],
                },
            )
            denied_export = other_client.get(
                f"/api/v1/trips/{trip_id}/itineraries/{itinerary['id']}/pdf"
            )
        self.assertEqual(denied.status_code, 404)
        self.assertEqual(denied_edit.status_code, 404)
        self.assertEqual(denied_export.status_code, 404)

        # Save an itinerary cleanly from verified Geoapify places without requiring AI quota
        verified_save = self.client.post(
            f"/api/v1/trips/{trip_id}/itineraries",
            headers=self.mutate_headers(),
            json={"mode": "verified_places"},
        )
        self.assertEqual(verified_save.status_code, 201, verified_save.text)
        verified_id = verified_save.json()["id"]
        self.assertEqual(verified_save.json()["status"], "saved")

        # Invalid UUID returns HTTP 422 cleanly, not HTTP 500
        bad_uuid = self.client.get(f"/api/v1/trips/{trip_id}/itineraries/not-a-uuid")
        self.assertEqual(bad_uuid.status_code, 422)

        # Other user cannot delete itinerary
        with other_client:
            self.authenticate(other_client, "third@example.test")
            denied_del = other_client.delete(
                f"/api/v1/trips/{trip_id}/itineraries/{verified_id}",
                headers=self.mutate_headers(other_client),
            )
        self.assertEqual(denied_del.status_code, 404)

        # Owner deletes itinerary cleanly
        deleted_itin = self.client.delete(
            f"/api/v1/trips/{trip_id}/itineraries/{verified_id}",
            headers=self.mutate_headers(),
        )
        self.assertEqual(deleted_itin.status_code, 204)
        self.assertEqual(
            self.client.get(f"/api/v1/trips/{trip_id}/itineraries/{verified_id}").status_code,
            404,
        )

    def test_itinerary_keeps_partial_discovery_state_without_provider_data(self):
        body = self.trip_body()
        body["destination_latitude"] = 40.7128
        body["destination_longitude"] = -74.0060
        saved = self.client.post(
            "/api/v1/trips",
            headers=self.mutate_headers(),
            json=body,
        )
        self.app.state.itinerary_generator = FakeItineraryGenerator()

        generated = self.client.post(
            f"/api/v1/trips/{saved.json()['id']}/itineraries",
            headers=self.mutate_headers(),
            json={},
        )

        self.assertEqual(generated.status_code, 201, generated.text)
        document = generated.json()["itinerary_data"]
        self.assertEqual(document["discovery"]["restaurant_status"], "unavailable")
        self.assertEqual(document["discovery"]["restaurants"], [])
        self.assertEqual(document["days"][0]["activities"], [])
        self.assertEqual(document["days"][1]["activities"][0]["source"], "ai_suggestion")


if __name__ == "__main__":
    unittest.main()
