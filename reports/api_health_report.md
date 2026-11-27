# Fresh API Health Report

- **Audit timestamp:** 2026-11-26T20:37:41+05:30
- **Environment:** Windows 10; Python 3.11.9; `APP_ENV=development`
- **Mode:** Fresh controlled live checks plus read-only database and application checks.
- **Overall status:** **FAIL** — Gemini generation and both Geoapify endpoints failed; database is behind Alembic head; SendGrid sender lookup is limited.

## Safety and credential handling

- `.env` was loaded without printing or changing its values. No source code, environment file, provider setting, database data, or migration was modified.
- `.env.example` contains non-placeholder credential-like values. During inspection, those values appeared in internal tool output; none are reproduced in this report. Treat the affected credentials as exposed and rotate them through the providers' secure dashboards, then replace the sample-file values with placeholders. No rotation or file edit was performed during this audit.
- No email, booking, payment, database write, or migration was performed. The live checks used one Gemini generation, one Gemini metadata lookup, one flight search, one hotel search, one autocomplete call, one Places call, and read-only SendGrid endpoints. SendGrid scopes were read twice to retain the permission names; sender lookup was read once.
- The workspace is not a Git repository, so tracked-file status and repository history could not be verified.

## Fresh integration results

| Integration | Status | Test / endpoint | HTTP status | Response time | Result |
|---|---|---|---:|---:|---|
| PostgreSQL / Alembic | WARNING | SQLAlchemy connection, `SELECT 1`, revision and schema inspection | N/A | 7,547 ms | Connection and query passed; applied revision `78f4c20e1b9a` is behind head `c6e8f2a15d90`; 3 of 17 model tables are missing. |
| Gemini | FAIL | Read-only model metadata lookup plus one minimal `generateContent` request using `gemini-3.6-flash`; generation retries disabled | 200 metadata / 503 generation | 1,625 ms metadata / 2,110 ms generation | Metadata returned HTTP 200 and listed `generateContent`; the generation request returned a provider service error. Quota remains unverified. |
| SerpApi | PASS | `GET /search`, checked through the application SerpApi client; aggregate of flight and hotel checks | N/A | 5,844 ms total | Both requests returned valid provider response schemas. The adapter does not expose HTTP status. |
| Flight search | PASS | SerpApi `GET /search`, `engine=google_flights` | N/A | 3,140 ms | Valid response schema; 39 results. |
| Hotel search | PASS | SerpApi `GET /search`, `engine=google_hotels` | N/A | 2,704 ms | Valid response schema; 18 properties. |
| Geoapify autocomplete | FAIL | `https://api.geoapify.com/v1/geocode/autocomplete` | 401 | 406 ms | Provider rejected the configured credential. |
| Geoapify Places | FAIL | `https://api.geoapify.com/v2/places` | 401 | 578 ms | Provider rejected the configured credential; application adapter did not receive a valid response. |
| SendGrid | WARNING | `GET /v3/scopes` then `GET /v3/verified_senders` | 200, then 403 | 1,672 ms for initial pair | Authentication succeeded; sender lookup was denied. Scopes were read a second time to retain scope names; that extra request was not timed. No email was sent. |
| LangSmith | SKIPPED | Tracing connectivity | N/A | N/A | Tracing is disabled, so no trace was sent. A configured key does not enable tracing. |
| Frankfurter exchange rates | NOT CONFIGURED | Optional `EXCHANGE_RATE_PROVIDER` integration | N/A | N/A | Provider is not selected in current settings; no request was made. |
| Bus inventory | NOT CONFIGURED | Optional `BusSearchProvider` interface | N/A | N/A | No live provider is configured or injected; no request was made. |
| MapTiler | NOT CONFIGURED | Repository/configuration inspection | N/A | N/A | No MapTiler integration is used by the application; no request was made. |

### Failure details and likely causes

- **Gemini — FAIL, HTTP 503 generation.** One read-only `GET /v1beta/models/{model}` returned HTTP 200, and the model metadata listed `generateContent`. A single minimal generation then returned HTTP 503 in 2.1 seconds. This verifies metadata access and that the configured model advertises generation, but not current generation availability or account quota. The generation check intentionally retained neither the raw response body nor an internal provider error code. No second generation was made. Check Google AI service status and account quota before retrying once.
- **Geoapify — FAIL, HTTP 401 on both autocomplete and Places.** Source inspection confirms the application uses `GEOAPIFY_API_KEY`, the documented autocomplete and Places endpoints, and the `apiKey` request parameter. Failure on both API paths points to a rejected credential or provider-side project/access restriction, rather than a code-side variable-name mismatch. The response body was omitted, so the exact provider-side reason is unknown. Verify key status, project/API access, restrictions, and quota in Geoapify's dashboard; then perform one local status-only request after updating credentials.
- **SendGrid — WARNING, scopes 200 / verified senders 403.** The scopes endpoint returned `2fa_required`, `mail.send`, and `sender_verification_eligible`; the key authenticates. Despite these scopes, `GET /v3/verified_senders` returned 403, so sender verification could not be established. The [official endpoint documentation](https://www.twilio.com/docs/sendgrid/api-reference/sender-verification/get-all-verified-senders) specifies API-key authentication and documents 403, but the sanitized live check did not retain the provider's error body. The exact account-side cause therefore remains unproven; account/feature eligibility or endpoint-level access is likely. The configured sender passed syntax validation, but its value is intentionally withheld. Confirm account eligibility and sender/domain verification in the dashboard or with SendGrid support. `mail.send` was present, but no email was sent.
- **Database — WARNING, migrations pending.** `SELECT 1` succeeded and SQLAlchemy initialized a `QueuePool` (default size 5); `pool_pre_ping` and a five-second connection timeout are configured. The database records `78f4c20e1b9a`, while the current single Alembic head is `c6e8f2a15d90`. The two unapplied revisions are `2b7c9e6d4a10` and `c6e8f2a15d90`. Of 17 current model tables, 14 exist; missing tables are `trip_search_comparisons`, `saved_trip_comparisons`, and `exchange_rate_cache`. No migration was generated or applied.

## Database migration inspection

The current linear migration chain continues from the previously applied revision:

1. `2b7c9e6d4a10_add_trip_search_comparisons.py` adds `trip_search_agent_runs.provider_request_data` and creates `trip_search_comparisons`.
2. `c6e8f2a15d90_add_saved_trip_comparison_and_shared_fx_cache.py` adds destination coordinates to saved trips, source/version fields to saved itineraries, and creates `saved_trip_comparisons` and `exchange_rate_cache`. Its recorded Create Date is 2026-11-27, one day after this audit timestamp; confirm migration timestamp metadata if that is unexpected.

These are pending schema changes, not permission to apply them. Review the migration operations, their foreign keys/check constraints, and expected application impact, then obtain explicit deployment approval before running them. No `stamp`, upgrade, downgrade, or schema mutation was performed.

## FastAPI health checks

| Endpoint | HTTP | Status | Notes |
|---|---:|---|---|
| `/health` | 200 | `ok` | Liveness returned without provider calls. |
| `/health/live` | 200 | `ok` | Liveness returned without provider calls. |
| `/health/ready` | 503 | `not_ready` | Database readiness is false because the applied revision is behind; other provider outcomes were unknown in this fresh process. |
| `/health/integrations` | 200 | `configuration_only` | No provider probes were triggered. |

Response checks found no configured secret values in any of these health responses.

## Regression and application-level validation

- `poetry run python -m unittest discover -s tests -v` — **121 passed, 0 failed, 0 skipped**. This includes database/migration, provider-mock, retry, and health-endpoint tests. No test sent a real email or called a provider.
- `poetry run ruff check .` — passed.
- `poetry check --lock` — passed; Poetry emitted existing metadata deprecation warnings.
- FastAPI started under `TestClient`; all four health endpoints returned the statuses above.
- Gemini's application retry wrapper remains bounded: at most one retry for 502/504, at most three retries for other configured transient statuses, with jitter and `Retry-After` handling. Authentication, invalid-request/model, and timeout errors are not retried. The unit suite includes retry exhaustion, timeout, auth, invalid-model, and secret-redaction tests. The live health request deliberately disabled retries to avoid duplicate generation.
- Existing Geoapify adapters validate/normalize autocomplete and Places responses. The live 401 prevented successful normalization; the exact provider body was not captured.
- The SendGrid health checker uses only GET endpoints. The separate `backend/test_sendgrid.py` calls `send()` and was not run.

## Historical comparison

Compared with [remediation_report.md](./remediation_report.md):

| Integration | Historical remediation result | Fresh result |
|---|---|---|
| PostgreSQL / Alembic | PASS at `78f4c20e1b9a`; 14 tables present | WARNING: still at `78f4c20e1b9a`; current head is `c6e8f2a15d90`; 3 new model tables are missing. |
| Gemini | FAIL: generation returned HTTP 503; prior metadata lookup passed | FAIL: fresh model metadata returned HTTP 200 and listed `generateContent`, but generation returned HTTP 503; quota remains unverified. |
| Geoapify | FAIL: autocomplete returned HTTP 401 | FAIL: autocomplete and Places each returned HTTP 401. |
| SendGrid | WARNING: scopes request passed; sender lookup returned HTTP 403 | WARNING: same outcome in fresh read-only checks. |
| SerpApi / flights / hotels | Previously passed; not re-run in remediation | PASS: both fresh searches returned valid schemas. |
| LangSmith | SKIPPED because tracing was disabled | SKIPPED; still disabled, no trace sent. |
| MapTiler | NOT CONFIGURED / unused | NOT CONFIGURED / unused. |

The historical `api_health_report.md` said `.env.example` contained placeholders. That statement is superseded: the current audit found non-placeholder credential-like values in that file. No values are repeated here.

## Priority next actions

1. **Credential exposure:** Treat the credential-like values in `.env.example` and those shown in tool output as exposed. Rotate affected credentials through provider dashboards, replace sample-file values with placeholders, and review repository/history once Git metadata is available. These actions were not performed.
2. **Database readiness:** Review the two unapplied migration files and obtain explicit approval before applying them through the normal deployment process. Do not stamp the database.
3. **Geoapify:** Verify the key/project and endpoint permissions, then locally re-test autocomplete and Places after correcting provider-side access.
4. **Gemini:** Check service status, model availability, and account quota; retry only one minimal generation when appropriate.
5. **SendGrid:** Confirm account eligibility, read scope for verified senders, and sender/domain verification. Keep sending disabled until explicitly approved.
6. **No action indicated:** SerpApi flight and hotel checks passed. LangSmith, Frankfurter, bus inventory, and MapTiler remain disabled/unconfigured by design.

## Files changed

- Updated `reports/api_health_report.md` with the fresh audit and retained the previous snapshot below it as historical.
- Created `reports/api_health_report.json` with the machine-readable results.
- No application source, tests, `.env`, `.env.example`, provider configuration, or database schema/data was changed.

---

## Historical baseline (previous report content)

> The following snapshot is retained for comparison only; its results are not fresh.

- Generated: 2026-11-26T12:55:56.763699+00:00
- Mode: live connectivity checks
- Safety: no email, booking, payment, or database write operations were performed.

| Integration | Status | Test performed | Result | HTTP status | Response time | Error category | Recommendation |
|---|---|---|---|---:|---:|---|---|
| DATABASE | WARNING | Initialize SQLAlchemy engine; run SELECT 1; inspect pool and Alembic revision. | SELECT 1 succeeded; SQLAlchemy pool=QueuePool (size=5); Alembic revision is missing or behind. | N/A | 6250.00 ms | migration_state | Review migrations and apply pending migrations through the normal deployment process. |
| GEMINI | FAIL | Send one minimal prompt with SDK retries disabled and a 15-second timeout. | The check failed (provider_unavailable). Provider details were not recorded. | 504 | 15422.00 ms | provider_unavailable | Check provider status and retry later. |
| SERPAPI | PASS | Aggregate the flight and hotel checks; no additional provider request. | Flight status: PASS; hotel status: PASS. | N/A | 3938.00 ms | None | No action required. |
| FLIGHT PROVIDER | PASS | Run one minimal Google Flights search through the existing SerpApi client. | Provider returned a valid response schema with 39 result(s). | N/A | 1735.00 ms | None | No action required. |
| HOTEL PROVIDER | PASS | Run one minimal Google Hotels search through the existing SerpApi client. | Provider returned a valid response schema with 18 result(s). | N/A | 2203.00 ms | None | No action required. |
| GEOAPIFY | FAIL | Run one London autocomplete request through the existing Geoapify adapter. | The check failed (authentication). Provider details were not recorded. | 401 | 406.00 ms | authentication | Verify the Geoapify key, account status, and API access; do not share the key. |
| MAPTILER | NOT CONFIGURED | Repository source/configuration audit; no MapTiler integration is used. | Not used by the application; no request was made. | N/A | N/A | None | No action required unless a MapTiler feature is added. |
| SENDGRID | WARNING | GET /v3/scopes to verify authentication; inspect sender configuration without sending email. | API authentication passed via `/v3/scopes`; sender lookup returned HTTP 403, so sender verification could not be confirmed. | 403 | 1328.00 ms | permission_or_scope | Verify this sender in the SendGrid console or grant the key read access to verified senders. |
| LANGSMITH | SKIPPED | Write and complete one trace containing only synthetic health-check metadata. | Tracing is disabled; no trace was sent. | N/A | N/A | None | Enable ENABLE_LANGSMITH_TRACING only when tracing is intended. |

## Status meanings

- **PASS**: The relevant connectivity/authentication operation and response were verified.
- **FAIL**: A live check returned an error or invalid response.
- **WARNING**: Connectivity succeeded, but a capability such as sender verification or migration state could not be verified.
- **SKIPPED**: A configured integration was not tested because credentials are missing or an optional feature is disabled.
- **NOT CONFIGURED**: The application does not use this integration.

Provider response bodies, credentials, database URLs, sender addresses, and exception messages are intentionally excluded.

## Findings and follow-up

- **FastAPI health:** The configured app started; `/health`, `/health/live`, and
  `/health/integrations` returned HTTP 200. `/health/ready` returned HTTP 503. Database `SELECT 1`
  passed, but the migration/version readiness check needs review.
- **Database:** `SELECT 1` passed and SQLAlchemy initialized a `QueuePool` (size 5). The database's
  Alembic revision was not at the current migration head or was not recorded. The checker did not
  run migrations or modify data.
- **Gemini:** The single prompt returned HTTP 504 after approximately 15.4 seconds. The check did
  not retry. Check provider availability and model/account configuration before retrying.
- **SerpApi:** Both the Google Flights and Google Hotels searches returned valid response shapes.
  Empty results would still be treated as a successful connectivity/authentication check.
- **Geoapify:** Autocomplete returned HTTP 401. The configured credential was rejected; verify its
  account/API access or replace it locally. The `.env` file was not displayed or changed.
- **SendGrid:** The non-sending scopes request authenticated successfully. The verified-sender
  lookup returned HTTP 403, so the sender could not be confirmed with this API key's current access.
  No email was sent.
- **LangSmith:** Skipped because tracing is disabled; no trace was submitted.
- **MapTiler:** Not configured or used by the inspected application.
- **Sample configuration (historical statement):** The previous report recorded that `.env.example`
  contained placeholders. That observation is superseded by the fresh finding at the top of this
  report: the current file contains non-placeholder credential-like values. No Git metadata was
  available to verify tracked-file status.
