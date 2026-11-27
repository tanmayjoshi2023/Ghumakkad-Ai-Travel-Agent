# API and Database Remediation Report

**Assessment date:** 2026-11-26

## Executive summary

- PostgreSQL accepted a connection and `SELECT 1` succeeded. The database initially had no `alembic_version` table or application tables; after explicit user approval, the existing migration chain was applied and verified at head.
- The four existing Alembic revisions form one linear chain ending at `78f4c20e1b9a`. The existing migrations match current model metadata in the isolated SQLite migration test; no new revision is required.
- Gemini model metadata is accessible for the configured model, but one controlled generation request returned HTTP 503. Retry handling was updated and covered by mocks; the live check intentionally made only one generation request.
- Geoapify uses the expected environment variable, endpoint, and `apiKey` parameter, but its request returned HTTP 401. The credential or its provider-side access/restrictions must be corrected.
- SendGrid authentication through `/v3/scopes` succeeds. The configured sender is syntactically valid, but the verified-sender endpoint returns HTTP 403 with an account/feature-access denial. No email was sent.

`.env` was not displayed or modified. The approved migration created schema objects and the Alembic revision row; no existing application data was present or changed. No email, booking, or payment operation was performed.

## Database and migration assessment

### Before migration: read-only findings

- SQLAlchemy initialized the PostgreSQL engine and `SELECT 1` returned `1`.
- The connection pool is SQLAlchemy's `QueuePool` with the default pool size of 5; PostgreSQL `pool_pre_ping` is enabled and connection establishment has a 5-second timeout.
- `alembic_version` is absent, so the database has no recorded revision; this is not a recorded revision that is merely behind.
- All 14 current model tables are absent, and no other application tables were found. Column-level comparison against this database is therefore not possible.

### Existing migration chain and proposed effect

`alembic.ini` points to `migrations/`; `migrations/env.py` loads the configured database URL through `Settings` and uses `Base.metadata`. `alembic history` reports one head, with this chain:

1. `33790cf86469` — creates the initial user and travel tables.
2. `742a66d8a0c4` — creates the authentication rate-limit table and index.
3. `9207196d5264` — creates the geocoding cache and adds nullable `user_locations.coordinates_consented_at`.
4. `78f4c20e1b9a` — creates trip-search execution, agent-run, and event tables with indexes and foreign keys.

The upgrade operations are table/index creation and one nullable-column addition. Their downgrade functions drop those objects and must not be run against the target database. `command.check()` reported no model/migration drift after applying the chain to a temporary SQLite database; this did not touch PostgreSQL.

**Approval and execution:** The user confirmed the configured PostgreSQL database as the intended target and approved the upgrade. `poetry run alembic upgrade head` completed successfully. Read-only verification then confirmed `SELECT 1`, recorded revision `78f4c20e1b9a` matching the sole migration head, all 14 model tables present, and no extra application tables. No migration was generated, and `alembic stamp` was not used.

## Provider findings and root causes

### Gemini

- Configuration uses `GEMINI_API_KEY` (with `GOOGLE_API_KEY` supported as an alternative) and `GEMINI_MODEL`; the configured model is `gemini-3.6-flash`.
- A read-only model metadata request succeeded and confirmed `generateContent` is supported. This verifies model metadata access, not generation quota.
- One controlled minimal generation request returned **HTTP 503** in approximately **3,328 ms**. The earlier audit observed HTTP 504. The current evidence points to a transient provider/gateway availability failure, not a model-not-found or credential-authentication error. No 429 response was observed; account quota cannot be independently established from this check.
- `agents/agent.py` uses a 20-second request timeout and disables SDK-internal retries; calls run through synchronous LangGraph/FastAPI handlers, not an `async def` event loop.
- `agents/gemini_client.py` now retries transient HTTP 502/504 gateway failures at most once, limiting possible duplicate inference cost. Other retryable 429/500/503 errors retain at most three retries. Exponential delays include jitter and honor `Retry-After` up to the configured 30-second bound. Authentication, invalid-request/model, and client/network timeout errors are not retried; a timeout may occur after the provider has processed a request.

**Resolution/manual step:** Keep the configured model unchanged. Check Google AI service status and account quota, then retry a single controlled generation when service is available. Model metadata success alone does not establish generation availability or quota.

### Geoapify

- The application reads `GEOAPIFY_API_KEY` through `Settings.geoapify_api_key_value`.
- The adapter calls Geoapify's autocomplete endpoint, `https://api.geoapify.com/v1/geocode/autocomplete`, with the documented `apiKey` query parameter and a 5-second timeout.
- The live request returned **HTTP 401**. The variable name, config loading path, endpoint, and authentication parameter match the application implementation; this is not an environment-variable naming mismatch. The provider rejected the supplied credential. The exact provider-side reason (revoked/incorrect key, project access, or restrictions) cannot be distinguished from the status alone.

**Manual verification, without printing the key or response body:** In the Geoapify dashboard, confirm that the key is active, belongs to the intended project, and permits server-side Geocoding API use; check any IP/domain restrictions and account quota. Confirm the local setting is named exactly `GEOAPIFY_API_KEY`. To make a single safe request, read the key locally with `dotenv_values(".env")`, URL-encode it as the `apiKey` parameter, request the autocomplete endpoint for a generic place with a 5-second timeout, and print only the HTTP status. Do not paste the key into a browser URL, shell history, ticket, or report.

### SendGrid

- The backend reads `SENDGRID_API_KEY` and `SENDGRID_FROM_EMAIL`. The configured sender value passes local syntax validation; its address is intentionally not included here.
- `GET /v3/scopes` returned **HTTP 200**, proving the key authenticates to SendGrid. The returned scope names included `sender_verification_eligible`.
- `GET /v3/verified_senders` returned **HTTP 403**. A sanitized classification of the provider error indicated account/feature access denial. The sender lookup is read-only and no email was sent. The evidence does not establish that the sender is verified or that the key can send email.
- SendGrid's documented API-key controls include **Sender Authentication** under Custom Access. The 403 despite successful authentication indicates endpoint/account access—not a malformed client initialization. The error indicates account/feature access denial; the precise remedy may be account eligibility or the key's Sender Authentication permission.

**Manual dashboard steps:** In SendGrid, open **Settings → API Keys**, edit or create a least-privilege key with the required **Sender Authentication** read access, and confirm the account has Sender Verification access. In **Settings → Sender Authentication**, verify the exact `SENDGRID_FROM_EMAIL` sender/domain. If the read-only lookup still returns 403, ask SendGrid support to confirm account eligibility and endpoint access. The application's actual email-delivery path also requires **Mail Send** permission, but that permission was not tested because no email may be sent without explicit approval.

### Other integrations

- **SerpApi / Google Flights / Google Hotels:** Both search response schemas passed in the prior audit. Not repeated during this remediation to avoid unnecessary provider usage.
- **LangSmith:** Optional tracing is disabled; no trace was sent.
- **MapTiler:** Not used or configured by the inspected application.

## Production-readiness review

- PostgreSQL connection timeout is 5 seconds; `pool_pre_ping` is enabled. Pool sizing otherwise uses SQLAlchemy defaults.
- Geoapify timeout is 5 seconds; SendGrid client timeout is 10 seconds; Gemini application timeout is 20 seconds. The health checker uses a 15-second Gemini timeout and SDK retries disabled.
- Gemini retries are bounded and distinguish transient HTTP statuses from authentication/invalid-request and client-timeout errors. SerpApi retains its existing bounded retry behavior. SendGrid is not automatically retried, avoiding duplicate email sends.
- Provider errors exposed to API clients are sanitized. Gemini logs redact configured secret-looking environment variables; the readiness database warning logs only the exception type.
- `/health` and `/health/live` remain lightweight and do not call providers. `/health/integrations` reports configuration plus cached observations and exposes no credentials. `/health/ready` checks required configuration, database connectivity, the Alembic version row, and cached provider outcomes; it makes no live external-provider requests.
- Provider outcomes from normal application traffic are now cached in-process for five minutes. A recent known provider failure marks `/health/ready` as 503; success recovers that provider's cached state. Unknown or stale states are reported as `unknown` and do not trigger probes. `/health/integrations` includes those cached statuses without making network calls or exposing credentials.
- **Readiness limitation:** the controlled Gemini/Geoapify/SendGrid checks were run by separate diagnostic processes, so they did not populate the API process's cache. The post-migration API readiness check returned 200 with no in-process provider failures recorded. Live remote checks remain intentionally excluded to avoid repeated LLM, search, geocoding, or email-provider calls. Use deliberate checks when needed; their results do not automatically update a different API process.
- No Git metadata is present in this workspace, so tracked-secret status could not be independently verified. `.env` was not displayed or changed; `.env.example` contains placeholders.

## Files changed in this remediation

- `agents/gemini_client.py` — transient gateway statuses, one-retry gateway cap, status-specific error messages.
- `agents/observability.py` — five-minute in-process provider outcome cache.
- `backend/main.py` — cached readiness/integration status without probing and safe warning when the readiness database check fails.
- `tests/test_gemini_client.py` — tests for 504 retry limit, `Retry-After`, and avoiding repeated gateway-timeout requests.
- `tests/test_observability.py` and `tests/test_backend_api.py` — cache freshness and readiness degradation coverage.
- `README.md` and `docs/architecture.md` — health endpoint and cache behavior documentation.
- `reports/remediation_report.md` — this report.

No migration file, dependency manifest, or environment file was changed.

## Validation

- `poetry run python -m unittest discover -s tests -v` — **96 tests passed**, including provider mocks, cached readiness, database model/migration tests, and an isolated SQLite upgrade/model-drift check.
- `poetry run ruff check .` — passed.
- Targeted Ruff on the remediation source and test files — passed.
- `poetry check --lock` — passed (with existing Poetry metadata deprecation warnings).
- `poetry run alembic history` / `poetry run alembic heads` — one linear chain; head `78f4c20e1b9a`.
- Approved PostgreSQL migration — completed; read-only verification confirmed revision `78f4c20e1b9a`, all 14 model tables, and `SELECT 1`.
- FastAPI after migration and cache update — `/health` HTTP 200, `/health/ready` HTTP 200 with database `ready` and providers `unknown` (no in-process calls), `/health/integrations` HTTP 200; no credentials exposed.
- Gemini model metadata — passed; one controlled generation request — **HTTP 503**.
- Geoapify live check — **HTTP 401** (prior audit).
- SendGrid read-only scopes check — **HTTP 200**; verified-sender lookup — **HTTP 403**. No email was sent.

## Final status

| Integration | Status | Issue | Resolution / next step |
|---|---|---|---|
| PostgreSQL / Alembic | PASS | Approved migration is at head `78f4c20e1b9a`; all 14 model tables are present and readiness is 200. | No further migration required. |
| Gemini | FAIL | Model metadata is available; controlled generation returned HTTP 503. | Bounded retry fix implemented; check provider status/quota and retry one controlled generation later. |
| SerpApi | PASS | Prior flight/hotel connectivity checks passed. | No change; not re-run to avoid extra usage. |
| Flight provider | PASS | Prior Google Flights response schema passed. | No change. |
| Hotel provider | PASS | Prior Google Hotels response schema passed. | No change. |
| Geoapify | FAIL | Autocomplete returned HTTP 401. | Verify/replace the local key and check project/API access and restrictions. |
| SendGrid | WARNING | Scopes authentication passes; sender lookup is denied with HTTP 403. | Grant Sender Authentication read access and confirm account eligibility and sender verification. |
| LangSmith | SKIPPED | Tracing is disabled. | No action unless tracing is intentionally enabled. |
| MapTiler | NOT CONFIGURED | No MapTiler integration is used. | No action. |

## Commands

Run local regression checks:

```powershell
poetry run python -m unittest discover -s tests -v
poetry run ruff check agents/gemini_client.py tests/test_gemini_client.py backend/main.py
poetry check --lock
```

Inspect migrations without applying them:

```powershell
poetry run alembic history
poetry run alembic heads
```

The approved migration has already been applied and verified. For a future deployment only, after confirming the target and obtaining approval, use:

```powershell
poetry run alembic upgrade head
poetry run python scripts/check_apis.py --live
```

`--live` makes external requests (including a Gemini prompt and flight/hotel searches); run it deliberately, not as a frequent health probe.

## Official provider references

- [Gemini models API](https://ai.google.dev/api/models/get-model)
- [SendGrid Sender Verification API](https://www.twilio.com/docs/sendgrid/api-reference/sender-verification)
- [SendGrid API keys and permissions](https://www.twilio.com/docs/sendgrid/ui/account-and-settings/api-keys)
