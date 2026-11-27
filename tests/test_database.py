import tempfile
import unittest
from datetime import timezone
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import UUID

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError

from backend.database import create_database_engine, create_session_factory
from backend.models import Base, User, UserLocation, UserProfile
from backend.settings import Settings


ROOT = Path(__file__).resolve().parents[1]


class DatabaseModelTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_database_engine(
            Settings(_env_file=None, app_env="test"),
            "sqlite+pysqlite:///:memory:",
        )
        Base.metadata.create_all(self.engine)
        self.sessions = create_session_factory(self.engine)

    def tearDown(self):
        self.engine.dispose()

    def test_persists_uuid_user_profile_location_and_utc_timestamps(self):
        with self.sessions() as session:
            user = User(
                full_name="Test Traveler",
                email="traveler@example.test",
                password_hash="argon2id-hash",
            )
            session.add(user)
            session.flush()
            location = UserLocation(
                user_id=user.id,
                label="Home",
                country="United States",
                country_code="US",
                city="Seattle",
            )
            profile = UserProfile(user_id=user.id, default_location=location)
            session.add_all([location, profile])
            session.commit()

            stored_user = session.get(User, user.id)
            stored_profile = session.get(UserProfile, profile.id)
            self.assertIsInstance(stored_user.id, UUID)
            self.assertEqual(stored_profile.default_location.city, "Seattle")
            self.assertEqual(stored_user.created_at.utcoffset(), timezone.utc.utcoffset(None))

    def test_unique_email_and_default_location_ownership_are_enforced(self):
        with self.sessions() as session:
            owner = User(
                full_name="Owner",
                email="owner@example.test",
                password_hash="hash",
            )
            other = User(
                full_name="Other",
                email="other@example.test",
                password_hash="hash",
            )
            session.add_all([owner, other])
            session.flush()
            location = UserLocation(
                user_id=other.id,
                label="Home",
                country="Canada",
                country_code="CA",
            )
            session.add(location)
            session.commit()
            duplicate_email = User(
                full_name="Duplicate",
                email=owner.email,
                password_hash="hash",
            )
            session.add(duplicate_email)
            with self.assertRaises(IntegrityError):
                session.flush()
            session.rollback()

            owner = session.query(User).filter_by(email="owner@example.test").one()
            other_location = session.query(UserLocation).filter_by(user_id=other.id).one()
            session.add(UserProfile(user_id=owner.id, default_location_id=other_location.id))
            with self.assertRaises(IntegrityError):
                session.commit()

    def test_postgresql_url_without_explicit_driver_uses_psycopg(self):
        engine = create_database_engine(
            Settings(_env_file=None, app_env="test"),
            "postgresql://user:password@localhost/travel",
        )
        try:
            self.assertEqual(engine.url.drivername, "postgresql+psycopg")
            self.assertEqual(engine.dialect.driver, "psycopg")
        finally:
            engine.dispose()

    @patch("backend.database.create_engine")
    def test_postgresql_engine_uses_a_bounded_connection_timeout(self, create_engine):
        create_engine.return_value = Mock()
        create_database_engine(
            Settings(_env_file=None, app_env="test"),
            "postgresql://user:password@localhost/travel",
        )

        self.assertEqual(
            create_engine.call_args.kwargs["connect_args"],
            {"connect_timeout": 5},
        )
        self.assertTrue(create_engine.call_args.kwargs["pool_pre_ping"])


class DatabaseMigrationTests(unittest.TestCase):
    def test_initial_migration_upgrades_and_downgrades(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "migration.sqlite3"
            database_url = f"sqlite+pysqlite:///{database_path.as_posix()}"
            config = Config(str(ROOT / "alembic.ini"))
            config.attributes["database_url"] = database_url

            command.upgrade(config, "head")
            command.check(config)
            engine = create_engine(database_url)
            try:
                tables = set(inspect(engine).get_table_names())
                self.assertTrue(
                    {
                        "users",
                        "user_profiles",
                        "email_verification_records",
                        "user_locations",
                        "travel_preferences",
                        "saved_trips",
                        "travel_search_history",
                        "saved_itineraries",
                        "user_sessions",
                        "rate_limit_buckets",
                        "geocoding_cache",
                        "trip_search_executions",
                        "trip_search_agent_runs",
                        "trip_search_comparisons",
                        "trip_search_events",
                    }.issubset(tables)
                )
                self.assertIn(
                    "provider_request_data",
                    {
                        column["name"]
                        for column in inspect(engine).get_columns("trip_search_agent_runs")
                    },
                )
                self.assertIn(
                    "coordinates_consented_at",
                    {column["name"] for column in inspect(engine).get_columns("user_locations")},
                )
            finally:
                engine.dispose()

            command.downgrade(config, "base")
            engine = create_engine(database_url)
            try:
                self.assertNotIn("users", inspect(engine).get_table_names())
            finally:
                engine.dispose()


if __name__ == "__main__":
    unittest.main()
