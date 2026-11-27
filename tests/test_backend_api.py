import json
import os
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from pydantic import SecretStr, ValidationError
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from backend.main import create_app
from backend.dependencies import database_session, get_current_user
from backend.settings import Settings

ROOT = Path(__file__).resolve().parents[1]


class BackendApiTests(unittest.TestCase):
    def setUp(self):
        environment_patch = patch.dict(os.environ, {}, clear=True)
        environment_patch.start()
        self.addCleanup(environment_patch.stop)
        self.settings = Settings(
            _env_file=None,
            app_env="test",
            gemini_api_key=SecretStr("test-key"),
        )
        self.departure = (date.today() + timedelta(days=14)).isoformat()
        self.return_date = (date.today() + timedelta(days=18)).isoformat()

    def _request_body(self, **overrides):
        return {
            "origin": "San Francisco",
            "destination": "New York",
            "departure_date": self.departure,
            "return_date": self.return_date,
            "trip_type": "round_trip",
            **overrides,
        }

    def test_health_endpoints_do_not_call_external_providers(self):
        with patch.dict(
            os.environ,
            {"GEMINI_API_KEY": "", "GOOGLE_API_KEY": ""},
        ):
            settings = Settings(_env_file=None, app_env="test")
        app = create_app(
            settings,
            agent_factory=Mock(side_effect=AssertionError("agent must not be initialized")),
        )
        with TestClient(app) as client:
            root = client.get("/")
            self.assertEqual(root.status_code, 200)
            self.assertEqual(root.json()["status"], "ok")
            self.assertEqual(root.headers.get("x-content-type-options"), "nosniff")
            self.assertEqual(root.headers.get("x-frame-options"), "DENY")
            self.assertEqual(
                root.headers.get("referrer-policy"), "strict-origin-when-cross-origin"
            )
            api_root = client.get("/api/v1")
            self.assertEqual(api_root.status_code, 200)
            self.assertEqual(api_root.json()["api_prefix"], "/api/v1")
            self.assertEqual(client.get("/health").json(), {"status": "ok"})
            self.assertEqual(client.get("/health/live").json(), {"status": "ok"})
            integrations = client.get("/health/integrations")
            self.assertEqual(integrations.status_code, 200)
            self.assertFalse(integrations.json()["connectivity_checked"])
            self.assertNotIn("DATABASE_URL", integrations.text)
            self.assertNotIn("GEMINI_API_KEY", integrations.text)
            self.assertNotIn("SENDGRID_API_KEY", integrations.text)
            self.assertEqual(
                integrations.json()["integrations"]["database"],
                "not_configured",
            )
            self.assertEqual(client.get("/health/ready").status_code, 503)

    def test_recent_provider_failure_marks_readiness_not_ready_without_probes(self):
        settings = Settings(
            _env_file=None,
            app_env="test",
            auth_secret_key=SecretStr("test-auth-secret-key-that-is-at-least-32"),
            gemini_api_key=SecretStr("test-gemini-key"),
            sendgrid_api_key=SecretStr("test-sendgrid-key"),
            sendgrid_from_email="travel@example.com",
            geoapify_api_key=SecretStr("test-geoapify-key"),
            serpapi_api_key=SecretStr("test-serpapi-key"),
        )
        app = create_app(settings, agent_factory=Mock())
        database_engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        with database_engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"
            )
            connection.exec_driver_sql(
                "INSERT INTO alembic_version (version_num) VALUES (?)",
                (
                    ScriptDirectory.from_config(
                        Config(str(ROOT / "alembic.ini"))
                    ).get_heads()[0],
                ),
            )
        app.state.database_engine = database_engine
        recent_statuses = {
            "gemini": "not_ready",
            "serpapi": "unknown",
            "geoapify": "unknown",
            "sendgrid": "unknown",
        }

        with patch("backend.main.recent_provider_statuses", return_value=recent_statuses):
            try:
                with TestClient(app) as client:
                    response = client.get("/health/ready")
                    liveness = client.get("/health")
            finally:
                database_engine.dispose()

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["checks"]["database"], "ready")
        self.assertEqual(response.json()["checks"]["gemini"], "not_ready")
        self.assertEqual(liveness.status_code, 200)

    def test_readiness_rejects_database_behind_current_migration_head(self):
        app = create_app(
            Settings(_env_file=None, app_env="test"),
            agent_factory=Mock(),
        )
        database_engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        with database_engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"
            )
            connection.exec_driver_sql(
                "INSERT INTO alembic_version (version_num) VALUES ('old-revision')"
            )
        app.state.database_engine = database_engine

        try:
            with TestClient(app) as client:
                response = client.get("/health/ready")
        finally:
            database_engine.dispose()

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["checks"]["database"], "not_ready")

    def test_plan_endpoint_validates_request_and_preserves_provider_outcomes(self):
        tool_message = ToolMessage(
            content=json.dumps({"results": [{"price": 420, "currency": "USD"}], "count": 1}),
            tool_call_id="flight-call",
            name="flights_finder",
        )
        fake_agent = Mock()
        fake_agent.graph.invoke.return_value = {
            "messages": [
                HumanMessage(content="constructed request"),
                tool_message,
                AIMessage(content="### Flights\nOne verified option is available."),
            ]
        }
        enabled_tools = []

        def make_agent(tools):
            enabled_tools.extend(tools)
            return fake_agent

        app = create_app(self.settings, agent_factory=make_agent)
        app.dependency_overrides[get_current_user] = lambda: None
        body = self._request_body(
            requested_categories=["flights"],
            budget_amount="1200.00",
            budget_currency="usd",
            travel_styles=["budget", "food"],
        )
        with TestClient(app) as client:
            response = client.post("/api/v1/trips/plan", json=body)

        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["answer"], "### Flights\nOne verified option is available.")
        self.assertEqual(result["search_outcomes"][0]["category"], "flights")
        self.assertEqual(result["search_outcomes"][0]["status"], "success")
        self.assertEqual(result["search_outcomes"][0]["result_count"], 1)
        self.assertEqual(result["search_outcomes"][0]["results"][0]["price"], 420)
        self.assertEqual(enabled_tools, ["flights_finder"])
        prompt = fake_agent.graph.invoke.call_args.args[0]["messages"][0].content
        self.assertIn("Budget: 1200.00 USD", prompt)
        self.assertIn("Travel preferences: budget, food", prompt)

    def test_invalid_trip_dates_are_rejected_before_agent_creation(self):
        agent_factory = Mock(side_effect=AssertionError("invalid request reached the agent"))
        app = create_app(self.settings, agent_factory=agent_factory)
        app.dependency_overrides[get_current_user] = lambda: None

        with TestClient(app) as client:
            response = client.post(
                "/api/v1/trips/plan",
                json=self._request_body(return_date=self.departure, trip_type="one_way"),
            )

        self.assertEqual(response.status_code, 422)
        agent_factory.assert_not_called()

    def test_production_startup_rejects_missing_security_configuration(self):
        settings = Settings(_env_file=None, app_env="production")
        with self.assertRaisesRegex(RuntimeError, "PostgreSQL DATABASE_URL"):
            create_app(settings)

    def test_production_startup_requires_full_service_configuration(self):
        settings = Settings(
            _env_file=None,
            app_env="production",
            database_url="postgresql://user:password@localhost/travel",
            auth_secret_key=SecretStr("production-auth-secret-key-that-is-at-least-32"),
            gemini_api_key=SecretStr("test-gemini-key"),
            sendgrid_api_key=SecretStr("test-sendgrid-key"),
            sendgrid_from_email="travel@example.com",
            geoapify_api_key=SecretStr("test-geoapify-key"),
            serpapi_api_key=SecretStr("test-serpapi-key"),
            cors_origins="https://travel.example.com",
        )
        app = create_app(settings)
        try:
            self.assertEqual(app.state.settings.app_env, "production")
            self.assertIsNone(app.openapi_url)
            self.assertIsNone(app.docs_url)
        finally:
            app.state.database_engine.dispose()

    def test_trip_planning_requires_an_authenticated_session(self):
        settings = Settings(
            _env_file=None,
            app_env="test",
            gemini_api_key=SecretStr("test-key"),
            auth_secret_key=SecretStr("test-auth-secret-key-that-is-at-least-32"),
        )
        app = create_app(settings)
        app.dependency_overrides[database_session] = lambda: None
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/trips/plan",
                json=self._request_body(),
            )
        self.assertEqual(response.status_code, 401)

    def test_wildcard_cors_is_rejected(self):
        with self.assertRaises(ValidationError):
            Settings(_env_file=None, cors_origins="*")


if __name__ == "__main__":
    unittest.main()
