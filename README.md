# ✈️🧳 AI Travel Agent - Powered by LangGraph: A Practical Use Case 🌍
Welcome to the AI Travel Agent repository! This project uses LangGraph and Google Gemini to build a smart travel assistant that finds flights and hotels and can send personalized emails. The same Gemini model handles travel research, tool calls, and email generation.

## **Features**

- **Stateful Interactions**: The agent remembers user interactions and continues from where it left off, ensuring a smooth user experience.
- **Human-in-the-Loop**: Users have control over critical actions, like reviewing travel plans before emails are sent.
- **Gemini-powered**: Google Gemini handles both travel research and email generation.
- **Email Automation**: Automatically generates and sends detailed travel plans to users via email.


## **Store Your API Keys**

1. Create a `.env` file in the root directory of the project.
2. Add your API keys and environment variables to the `.env` file:
    ```plaintext
    GEMINI_API_KEY=your_gemini_api_key
    # Optional; defaults to gemini-3.6-flash
    GEMINI_MODEL=gemini-3.6-flash
    SERPAPI_API_KEY=your_serpapi_api_key
    SENDGRID_API_KEY=your_sendgrid_api_key

    ```

Make sure to replace the placeholders (`your_gemini_api_key`, `your_serpapi_api_key`, `your_sendgrid_api_key`) with your actual keys. You can also use `GOOGLE_API_KEY` instead of `GEMINI_API_KEY`.
LangSmith tracing is disabled by default. To opt in, set `ENABLE_LANGSMITH_TRACING=true` and configure `LANGCHAIN_API_KEY`; the application uses the `ai-travel-agent` project destination and removes conflicting LangSmith agent destination variables.

Search inputs are validated before they reach SerpApi. Gemini requests retry rate limits and temporary server errors at most three times with jittered backoff and respect `Retry-After`; model iterations and tool calls are capped. Identical completed queries reuse a result for only 15 seconds to prevent accidental duplicate submissions. The email action only runs after the user explicitly submits the email form.

### How to Run the Chatbot
To start the chatbot, run the following command:
```
poetry run streamlit run app.py
```

### Local FastAPI service (migration in progress)

Copy `.env.example` to `.env`, configure the Gemini key, and start the API:

```shell
poetry install
poetry run uvicorn backend.main:app --reload
```

The local API exposes `/health`, `/health/live`, `/health/ready`, `/health/integrations`, and
`POST /api/v1/trips/plan`. The liveness routes make no provider calls. Readiness checks required
configuration, the database, and recent provider outcomes observed during normal application
traffic; failed outcomes remain visible for five minutes, while unknown or stale outcomes do not
trigger probes. Integrations reports configuration and cached outcomes without making provider
requests or exposing credentials. The plan endpoint wraps the existing flight/hotel LangGraph
workflow, returns its actual provider outcomes, and requires an authenticated user session.
SQLAlchemy models and Alembic migrations define PostgreSQL persistence. The API also supports
email verification, login/logout, password reset, profile updates, user-owned locations, saved
trips, and search history. The legacy Streamlit app remains available during the migration.

### Next.js frontend, search comparison, and saved itineraries (Phases 7–8)

The Next.js App Router application lives in `frontend/`. It includes the landing page,
registration/email verification, sign-in, password reset, location onboarding, dashboard, and
trip planner. Start the API first, then run:

```powershell
Set-Location frontend
npm ci
Copy-Item .env.example .env.local
npm run dev
```

`BACKEND_API_ORIGIN` configures the server-side Next.js rewrite target (default
`http://127.0.0.1:8000`). Browser calls use the same-origin `/api/v1` path so the backend's
HttpOnly session cookie and readable CSRF cookie work without exposing credentials. Configure the
backend's exact `CORS_ORIGINS` to include the frontend origin, such as `http://localhost:3000`.
Never put provider or authentication secrets in a `NEXT_PUBLIC_*` variable.

Frontend checks:

```powershell
npm run typecheck
npm run lint
npm test
npm run format:check
npm run build
```

The planner submits to the authenticated `POST /api/v1/trips/searches` endpoint with an
`Idempotency-Key`. It runs the currently supported flight and hotel agents concurrently, persists
their actual state/results, and streams real events through
`GET /api/v1/trips/searches/{execution_id}/events`. The event stream replays from `Last-Event-ID`;
the browser's EventSource reconnect behavior resumes interrupted streams. Use
`GET /api/v1/trips/searches/{execution_id}` to retrieve the latest status/results and
`POST /api/v1/trips/searches/{execution_id}/cancel` to request cooperative cancellation. Active
provider calls are allowed to finish; cancellation does not fabricate an interrupted provider
result. All execution endpoints enforce session ownership, and mutations enforce CSRF.

The worker claims persisted jobs with renewable database leases. After a worker crash, an expired
lease may cause an in-flight provider call to be retried (at-least-once execution). PostgreSQL
multi-worker behavior still requires deployment verification. Apply migrations with
`poetry run alembic upgrade head` before using the execution endpoints.

The legacy synchronous `POST /api/v1/trips/plan` endpoint remains available for Streamlit and
existing clients. Search responses retain raw provider results and include normalized flight/hotel
fields where supported; the planner marks missing provider data rather than filling it in. Flight
and hotel choices can be saved per search through
`PUT /api/v1/trips/searches/{execution_id}/comparison`; the execution response returns the persisted
selections and deterministic budget snapshot. The comparison UI supports provider-order/price/duration
or rating sorting, provider-backed filters, and per-person/day expense assumptions. Budget totals
remain incomplete when required quotes, estimates, or currency conversions are unavailable. They
never treat missing optional expenses as zero or add taxes already included in a provider total.

Currency conversion is disabled unless configured. To enable Frankfurter's ECB reference rates, add
the following to `.env`:

```text
EXCHANGE_RATE_PROVIDER=frankfurter
EXCHANGE_RATE_API_URL=https://api.frankfurter.dev
EXCHANGE_RATE_CACHE_TTL_SECONDS=3600
```

Conversions preserve the original amount, rate provider/date, and retrieval time; stale rates are
marked and prevent a final total from being presented. With database persistence configured, rate
records are shared through the database rather than a per-process cache; PostgreSQL worker
concurrency still requires deployment verification.

Selections can also be attached to a saved trip with
`PUT /api/v1/trips/{trip_id}/comparison`. The endpoint verifies that the source execution belongs
to the current user and matches the saved trip, snapshots normalized and raw provider data, and
uses an expected-version check to prevent overwrites. `GET /api/v1/trips/{trip_id}` restores the
selection and budget snapshot even after its source search has been deleted.

Bus discovery uses a provider-neutral interface. No licensed Indian bus inventory provider or
credentials are configured, so `POST /api/v1/trips/{trip_id}/buses/search` returns an explicit
unavailable state instead of sample inventory. Restaurant and attraction discovery use the
Geoapify Places API when `GEOAPIFY_API_KEY` is configured; provider-supplied rating, price category,
hours, and website fields remain absent when Geoapify does not return them. Search
`POST /api/v1/trips/{trip_id}/places/search` requires coordinates from a destination selection.

AI itineraries are generated with the configured Gemini model and actual Geoapify place candidates.
Costs are derived by the deterministic Python budget service; provider venues are distinguished
from AI/user suggestions. Saved itineraries support editing, ordering, day regeneration with
optimistic versions, reopening, and PDF export:

- `POST /api/v1/trips/{trip_id}/itineraries`
- `GET /api/v1/trips/{trip_id}/itineraries`
- `GET/PUT /api/v1/trips/{trip_id}/itineraries/{itinerary_id}`
- `POST /api/v1/trips/{trip_id}/itineraries/{itinerary_id}/days/{day_index}/regenerate`
- `GET /api/v1/trips/{trip_id}/itineraries/{itinerary_id}/pdf`

No live provider or FX verification was performed for this implementation. Configure Geoapify,
Gemini, Frankfurter (optional), and the production PostgreSQL database before deployment. Bus search
remains unavailable until a licensed provider and its API terms/credentials are verified. Saved trip
briefs and recent provider searches use the authenticated `/api/v1/trips` and
`/api/v1/trips/search-history` endpoints.

### Database setup

For local development, set `DATABASE_URL` in `.env`, for example:

```text
DATABASE_URL=sqlite+pysqlite:///./dev.db
```

Production requires PostgreSQL with the psycopg driver:

```text
DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:5432/DB_NAME
```

Apply or roll back schema changes with Alembic:

```shell
poetry run alembic upgrade head
poetry run alembic downgrade -1
```

The schema uses UUID identifiers, UTC-aware timestamps, owner-constrained foreign keys, and
PostgreSQL JSONB for flexible preference and trip data. SQLite is supported for local development
and tests; production requires PostgreSQL.

### Authentication configuration

Set `AUTH_SECRET_KEY` to a random value of at least 32 characters and configure a verified
SendGrid sender in `SENDGRID_FROM_EMAIL` alongside `SENDGRID_API_KEY`. Generate a suitable secret
with:

```shell
poetry run python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Authentication is available under `/api/v1/auth`: register, verify-email, resend-verification,
login, logout, current-user, and password-reset request/confirm. OTPs expire after five minutes,
can be used once, and have attempt and resend limits. Session cookies are HttpOnly and SameSite=Lax;
mutating auth/profile/location requests require an allowed Origin and CSRF cookie/header pair.
Location CRUD is scoped to the current user, and selecting a default saved location sets the
profile's home/origin location. Coordinate storage requires explicit consent.

Set `GEOAPIFY_API_KEY` to enable `POST /api/v1/locations/search` address autocomplete. Results are
cached and source-attributed; a shared conservative rate limit protects the provider account.
The public Nominatim endpoint is not used for autocomplete because its policy prohibits that use.
Production startup requires PostgreSQL, an auth secret, Gemini, SerpApi, SendGrid, and Geoapify
configuration, a valid verified sender, and exact HTTPS CORS origins. Readiness also requires a
reachable database whose recorded Alembic revision matches the current migration head. The tagged
[`api_health_report.md`](reports/api_health_report.md) is a point-in-time check from
2026-11-26; no new live provider checks were run for Phase 8. Do not treat those historical results
as current availability or deploy until credentials and migrations have been verified in an
authorized environment.

### Using the Chatbot
Once launched, simply enter your travel request. For example:
> I want to travel to Amsterdam from Madrid from October 1st to 7th. Find me flights and 4-star hotels.


The chatbot will generate results that include logos and links for easy navigation.

> **Note**: The data is fetched via Google Flights and Google Hotels APIs. There’s no affiliation or promotion of any particular brand.


#### Email Integration
The email integration is implemented using the **human-in-the-loop** feature, allowing you to stop the agent execution and return control back to the user, providing flexibility in managing the travel data before sending it via email.

## Saved trips, discovery, and itineraries

Saved trips retain selected flight/hotel comparison snapshots and budget assumptions, including
after the originating search is removed. Version checks prevent stale concurrent edits. Restaurant
and attraction discovery uses Geoapify when configured; bus search reports unavailable until a
licensed provider is configured. Gemini can generate and regenerate day-wise itinerary suggestions
from discovered places, and users can edit, save, reopen, and export itineraries to PDF. Costs are
computed in Python and are estimates, not bookings.

Automated verification uses mocked providers: 126 backend tests pass at 88% aggregate coverage,
and 13 frontend tests, typecheck, lint, formatting, and production build pass. No live Gemini,
Geoapify, or exchange-rate requests were verified, and PostgreSQL multi-worker concurrency remains
untested.

## Development checks

CI runs the unit suite, Ruff lint checks, and coverage reporting on pushes and pull requests. Locally:

```shell
poetry install --with dev
poetry run ruff check .
poetry run coverage run --source=app,agents,backend -m unittest discover -s tests
poetry run coverage report --fail-under=70
```

Tests use mocks and do not require provider credentials. Live Gemini, SerpApi, SendGrid, and
Geoapify checks must be run in an authorized environment with valid credentials and may incur
provider charges. Run a configuration-only audit with:

```shell
poetry run python scripts/check_apis.py
```

Opt in to bounded live connectivity checks with:

```shell
poetry run python scripts/check_apis.py --live
```

Live mode performs one inexpensive Gemini prompt, one flight search, one hotel search, one
Geoapify autocomplete request, read-only SendGrid authentication/sender lookups, a database
`SELECT 1` and migration-state read, and (only when enabled) one synthetic LangSmith trace. It
does not send email, create bookings, make payments, or change database contents. The report is
written to `reports/api_health_report.md`.

## Deployment

The app can be deployed to any Docker-compatible host:

```shell
docker build -t ai-travel-agent .
docker run --rm -p 8501:8501 \
  -e GEMINI_API_KEY \
  -e SERPAPI_API_KEY \
  -e SENDGRID_API_KEY \
  ai-travel-agent
```

  The API image can be built with `docker build -f backend/Dockerfile -t ai-travel-api .`.
  Production API configuration requires PostgreSQL, authentication/email secrets, Gemini, SerpApi,
  SendGrid, Geoapify, and exact HTTPS CORS origins. Smoke-test provider credentials before public
  deployment.

Set secrets through the host's secret/environment-variable manager; do not copy `.env` into the
image or commit it. The image includes a Streamlit health check and listens on port 8501.
The API image defaults to `APP_ENV=production` and includes its Alembic files. Apply migrations
using the same environment configuration before starting the API:

```shell
docker run --rm --env-file .env ai-travel-api poetry run alembic upgrade head
docker run --rm -p 8000:8000 --env-file .env ai-travel-api
```

For local Docker testing, override `APP_ENV=development`; production mode requires PostgreSQL and
HTTPS CORS origins.

## API usage and estimated costs

The app emits structured `external_api_call` INFO log records for each Gemini attempt, SerpApi
search, SendGrid request, and Geoapify autocomplete call. Records include success, duration, HTTP
status where available, Gemini token usage, and an estimated cost when rates are configured.
Aggregated counters are available from
`agents.observability.metrics_snapshot()` for the current process only; they reset when the process
restarts and are not a durable billing ledger.

Optional cost-rate environment variables are:

```text
GEMINI_INPUT_USD_PER_1M_TOKENS
GEMINI_OUTPUT_USD_PER_1M_TOKENS
SERPAPI_USD_PER_SEARCH
SENDGRID_USD_PER_EMAIL
GEOAPIFY_USD_PER_REQUEST
```

Use the rates from your current provider plans. Without configured rates, calls and token usage
are still tracked, but cost is reported as unpriced rather than assumed to be zero.

Email sender and recipient addresses are checked before the email-generation or delivery API calls.
The sender must also be authorized by your SendGrid account.

## Modular Multi-Modal Platform & Frontend Routes

The platform includes:
- Modular backend services (`backend/services/`): `LocationAirportService`, `FlightSearchService`,
  `BusService`, `HotelDiscoveryService`, `TravelComparisonService`, `RecommendationService`, and
  `TravelSearchOrchestrator`.
- Extended FastAPI routes: `/api/v1/orchestrated-search`, `/api/v1/comparison/analyze`,
  `/api/v1/recommendations`, `/api/v1/currency/convert`, `/api/v1/airports/resolve`,
  `/api/v1/airports/nearby`, `/api/v1/users/me/travellers`, and `/api/v1/users/me/preferences`.
- Multi-page Next.js frontend with Light (Warm Sand) & Dark (Midnight Navy) themes and dedicated
  routes for `/`, `/search-results`, `/filters`, `/comparison`, `/hotels`, `/recommendations`,
  `/trips`, `/history`, `/travellers`, `/preferences`, `/settings`, `/about`, `/company`, `/contact`.

