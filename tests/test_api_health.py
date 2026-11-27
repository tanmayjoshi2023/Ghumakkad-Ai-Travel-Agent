import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from pydantic import SecretStr
from sqlalchemy import create_engine

from agents.tools.serpapi_client import SearchError
from backend.settings import Settings
from scripts import check_apis


class ApiHealthCheckTests(unittest.TestCase):
    def test_settings_load_environment_values_from_an_explicit_file(self):
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / "test.env"
            env_file.write_text(
                "GEMINI_API_KEY=unit-test-key\nSERPAPI_API_KEY=unit-test-serp\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {}, clear=True):
                settings = Settings(_env_file=env_file, app_env="test")

        self.assertTrue(settings.has_gemini_credentials)
        self.assertEqual(settings.serpapi_api_key_value, "unit-test-serp")

    def test_missing_integrations_are_skipped_without_network_requests(self):
        with patch.dict(os.environ, {}, clear=True):
            settings = Settings(_env_file=None, app_env="test")
            results = check_apis.check_integrations(settings, live=True)

        by_name = {result.name: result for result in results}
        self.assertEqual(by_name["DATABASE"].status, "SKIPPED")
        self.assertEqual(by_name["GEMINI"].status, "SKIPPED")
        self.assertEqual(by_name["FLIGHT PROVIDER"].status, "SKIPPED")
        self.assertEqual(by_name["HOTEL PROVIDER"].status, "SKIPPED")
        self.assertEqual(by_name["MAPTILER"].status, "NOT CONFIGURED")

    def test_one_unexpected_check_error_does_not_stop_other_integrations(self):
        with patch.dict(os.environ, {}, clear=True):
            settings = Settings(_env_file=None, app_env="test")
            with patch(
                "scripts.check_apis._check_database",
                side_effect=RuntimeError("private database detail"),
            ):
                results = check_apis.check_integrations(settings, live=True)

        by_name = {result.name: result for result in results}
        self.assertEqual(by_name["DATABASE"].status, "FAIL")
        self.assertEqual(by_name["GEMINI"].status, "SKIPPED")
        self.assertEqual(by_name["MAPTILER"].status, "NOT CONFIGURED")

    def test_database_check_runs_select_one_and_checks_migration_head(self):
        settings = Settings(
            _env_file=None,
            app_env="test",
            database_url=SecretStr("sqlite+pysqlite:///:memory:"),
        )
        engine = create_engine("sqlite+pysqlite:///:memory:")
        head = check_apis.ScriptDirectory.from_config(
            check_apis.Config(str(check_apis.ROOT / "alembic.ini"))
        ).get_heads()[0]
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"
            )
            connection.exec_driver_sql(
                "INSERT INTO alembic_version (version_num) VALUES (?)",
                (head,),
            )

        with patch("scripts.check_apis.create_database_engine", return_value=engine):
            result = check_apis._check_database(settings, live=True)

        self.assertEqual(result.status, "PASS")
        self.assertIn("SELECT 1 succeeded", result.result)
        self.assertIsNotNone(result.response_time_ms)

    def test_gemini_timeout_is_reported_without_retries(self):
        settings = Settings(
            _env_file=None,
            app_env="test",
            gemini_api_key=SecretStr("test-gemini-key"),
        )
        with patch(
            "scripts.check_apis.ChatGoogleGenerativeAI",
            return_value=SimpleNamespace(invoke=Mock(side_effect=TimeoutError())),
        ) as client_factory:
            result = check_apis._check_gemini(settings, live=True)

        self.assertEqual(result.status, "FAIL")
        self.assertEqual(result.error_category, "request_timeout")
        client_factory.assert_called_once()
        self.assertEqual(client_factory.call_args.kwargs["max_retries"], 0)

    def test_gemini_authentication_error_is_classified_without_details(self):
        settings = Settings(
            _env_file=None,
            app_env="test",
            gemini_api_key=SecretStr("test-gemini-key"),
        )

        class AuthenticationError(Exception):
            status_code = 401

        with patch(
            "scripts.check_apis.ChatGoogleGenerativeAI",
            return_value=SimpleNamespace(
                invoke=Mock(side_effect=AuthenticationError("sensitive provider response"))
            ),
        ):
            result = check_apis._check_gemini(settings, live=True)

        self.assertEqual(result.status, "FAIL")
        self.assertEqual(result.http_status, 401)
        self.assertEqual(result.error_category, "authentication")
        self.assertNotIn("sensitive provider response", result.result)

    def test_empty_gemini_response_is_invalid(self):
        settings = Settings(
            _env_file=None,
            app_env="test",
            gemini_api_key=SecretStr("test-gemini-key"),
        )
        with patch(
            "scripts.check_apis.ChatGoogleGenerativeAI",
            return_value=SimpleNamespace(invoke=Mock(return_value=SimpleNamespace(content=""))),
        ):
            result = check_apis._check_gemini(settings, live=True)
        self.assertEqual(result.status, "FAIL")
        self.assertEqual(result.error_category, "invalid_response")

    def test_empty_search_results_are_valid_and_rate_limits_are_reported(self):
        settings = Settings(
            _env_file=None,
            app_env="test",
            serpapi_api_key=SecretStr("test-serpapi-key"),
        )
        with patch(
            "scripts.check_apis.search_serpapi",
            return_value={"best_flights": []},
        ):
            success = check_apis._check_search(settings, True, flight_search=True)
        self.assertEqual(success.status, "PASS")
        self.assertIn("0 result(s)", success.result)

        error = SearchError(
            "sanitized provider error",
            status_code=429,
            error_category="quota_or_rate_limit",
        )
        with patch("scripts.check_apis.search_serpapi", side_effect=error):
            rate_limited = check_apis._check_search(settings, True, flight_search=True)
        self.assertEqual(rate_limited.status, "FAIL")
        self.assertEqual(rate_limited.http_status, 429)
        self.assertEqual(rate_limited.error_category, "quota_or_rate_limit")

        with patch(
            "scripts.check_apis.search_serpapi",
            return_value={"best_flights": "invalid"},
        ):
            invalid = check_apis._check_search(settings, True, flight_search=True)
        self.assertEqual(invalid.status, "FAIL")
        self.assertEqual(invalid.error_category, "invalid_response")

        unavailable = SearchError(
            "sanitized provider error",
            status_code=503,
            error_category="provider_unavailable",
        )
        with patch("scripts.check_apis.search_serpapi", side_effect=unavailable):
            provider_error = check_apis._check_search(settings, True, flight_search=True)
        self.assertEqual(provider_error.status, "FAIL")
        self.assertEqual(provider_error.http_status, 503)
        self.assertEqual(provider_error.error_category, "provider_unavailable")

    def test_geoapify_response_status_is_included(self):
        settings = Settings(
            _env_file=None,
            app_env="test",
            geoapify_api_key=SecretStr("test-geoapify-key"),
        )
        with patch(
            "scripts.check_apis.GeoapifyGeocoder.search_with_status",
            return_value=([], 200),
        ):
            result = check_apis._check_geoapify(settings, live=True)
        self.assertEqual(result.status, "PASS")
        self.assertEqual(result.http_status, 200)

    def test_sendgrid_checks_auth_and_sender_without_sending_email(self):
        settings = Settings(
            _env_file=None,
            app_env="test",
            sendgrid_api_key=SecretStr("test-sendgrid-key"),
            sendgrid_from_email="verified@example.test",
        )
        scopes = SimpleNamespace(status_code=200, body=b'{"scopes":[]}')
        verified = SimpleNamespace(
            status_code=200,
            body=b'{"results":[{"from_email":"verified@example.test"}]}',
        )
        client = Mock()
        client.client.scopes.get.return_value = scopes
        client.client.verified_senders.get.return_value = verified
        with patch("scripts.check_apis.SendGridAPIClient", return_value=client):
            result = check_apis._check_sendgrid(settings, live=True)

        self.assertEqual(result.status, "PASS")
        client.client.scopes.get.assert_called_once()
        client.client.verified_senders.get.assert_called_once()
        client.send.assert_not_called()

    def test_sendgrid_read_scope_failure_is_not_reported_as_invalid_credentials(self):
        settings = Settings(
            _env_file=None,
            app_env="test",
            sendgrid_api_key=SecretStr("test-sendgrid-key"),
            sendgrid_from_email="verified@example.test",
        )
        client = Mock()
        client.client.scopes.get.return_value = SimpleNamespace(status_code=403, body=b"")
        with patch("scripts.check_apis.SendGridAPIClient", return_value=client):
            result = check_apis._check_sendgrid(settings, live=True)

        self.assertEqual(result.status, "FAIL")
        self.assertEqual(result.http_status, 403)
        self.assertEqual(result.error_category, "permission_or_scope")

    def test_langsmith_disabled_does_not_send_a_trace(self):
        with patch.dict(os.environ, {}, clear=True):
            result = check_apis._check_langsmith(live=True)
        self.assertEqual(result.status, "SKIPPED")
        self.assertIn("no trace was sent", result.result)

    def test_report_contains_no_provider_response_or_credentials(self):
        results = [
            check_apis.CheckResult(
                name="GEMINI",
                status="FAIL",
                test="One prompt",
                result="The check failed (authentication). Provider details were not recorded.",
                error_category="authentication",
                recommendation=check_apis._recommendation("authentication"),
            )
        ]
        report = check_apis.render_report(results, live=True)
        self.assertNotIn("test-gemini-key", report)
        self.assertNotIn("sensitive provider response", report)
        self.assertIn("authentication", report)


if __name__ == "__main__":
    unittest.main()
