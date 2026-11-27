# AI Travel Companion: Architecture and Delivery Status

## Status and scope

This document records the architecture, data model, and verified delivery status for the migration
from the original Streamlit application. Phases 1–8 are implemented; live provider and production
PostgreSQL verification remain deployment gates. Keep the Streamlit application operational during
the API and frontend expansion.

## Phase 0 audit

The existing application contains:

- A Streamlit entry point in `app.py`.
- A bounded LangGraph workflow in `agents/agent.py`, using Gemini for tool selection and final
  responses.
- Flight and hotel tools backed by SerpApi in `agents/tools/`.
- A FastAPI backend with authentication, user locations, saved trips, and search history under
  `backend/routers/`.
- A Next.js App Router frontend under `frontend/`, with typed API integration and responsive
  public, authentication, onboarding, dashboard, and planner screens.
- Pydantic search-input validation, retries for transient provider errors, and per-request call
  limits.
- Explicit SendGrid email delivery, query deduplication, and process-local provider metrics.
- Unit tests, a GitHub Actions workflow, Ruff/coverage configuration, and a Docker deployment path.

Bus inventory and booking remain unavailable. Geoapify place discovery and saved itinerary
generation/editing are implemented; live provider credentials have not been verified.
The inspected sample environment files use placeholders; rotate any active credentials that may
have been copied into an earlier sample. Git metadata is not available in this workspace, so
tracked-file status could not be verified.

## Target architecture

```text
Next.js (TypeScript, browser)
  ├─ Planner and trip-comparison UI
  ├─ Typed API client; no provider credentials
  └─ Same-origin session cookie and typed API client
          │ REST + Server-Sent Events through the Next.js API rewrite
          ▼
FastAPI (Python 3.11)
  ├─ Versioned API routers and request/response schemas
  ├─ Authentication, authorization, validation, and rate limits
  ├─ Trip application service
  ├─ Existing LangGraph agent, retained behind an adapter
  ├─ Provider adapters (flight, hotel, and future providers)
  └─ PostgreSQL via SQLAlchemy 2.x and Alembic
          │
          ├─ Gemini / configured LLM provider
          ├─ Existing SerpApi flight and hotel searches
          ├─ SendGrid email
          └─ Future providers only after capability and policy review
```

Keep the current Streamlit app available during migration. The synchronous trip-planning API wraps
the existing agent and its validated search tools; it must not duplicate provider logic. The
frontend is moved to Next.js only after API-backed planner and result flows are usable.

### Service boundaries

- **API layer:** authentication, authorization, request validation, versioning, and HTTP transport.
  It must not contain LangGraph or provider-specific parsing logic.
- **Trip application service:** creates a validated trip request, coordinates searches, records
  partial results, and calculates totals from normalized prices.
- **Agent layer:** interprets the user's preferences and calls only registered provider adapters.
  External result text is untrusted input and must not override system instructions.
- **Provider adapters:** translate normalized requests to provider-specific calls and normalize
  returned data with source, currency, timestamp, and availability/estimate status.
- **Persistence layer:** SQLAlchemy models and repositories; schema changes are applied with
  Alembic migrations.
- **Frontend:** renders API state and user selections. It never contains provider keys and never
  invents results or progress states.

The existing planner endpoint is synchronous and returns the completed answer plus actual provider
outcomes. The asynchronous execution API is separate; keep the synchronous endpoint operational
for Streamlit and existing clients.

## Database design

Use PostgreSQL, SQLAlchemy 2.x typed models, Alembic migrations, UUID primary keys, UTC timestamps,
and `NUMERIC`/Python `Decimal` for monetary values. Store currency as an ISO 4217 code. Keep
frequently queried fields relational; use JSONB only for provider-specific metadata and
user-defined preference details.

```mermaid
erDiagram
    USERS ||--|| USER_PROFILES : has
    USERS ||--o{ OTP_CHALLENGES : verifies
    USERS ||--o{ SAVED_LOCATIONS : owns
    USERS ||--o{ TRIPS : creates
    USERS ||--o{ TRIP_SEARCH_EXECUTIONS : submits
    TRIP_SEARCH_EXECUTIONS ||--o{ TRIP_SEARCH_AGENT_RUNS : runs
    TRIP_SEARCH_EXECUTIONS ||--o{ TRIP_SEARCH_EVENTS : emits
    TRIPS ||--o{ SEARCH_RUNS : runs
    SEARCH_RUNS ||--o{ TRAVEL_OPTIONS : returns
    TRIPS ||--o{ TRIP_SELECTIONS : selects
    TRAVEL_OPTIONS ||--o{ TRIP_SELECTIONS : selected_as
    TRIPS ||--o{ ITINERARIES : has
    ITINERARIES ||--o{ ITINERARY_DAYS : contains
    ITINERARY_DAYS ||--o{ ITINERARY_ITEMS : contains
    USERS ||--o{ SECURITY_EVENTS : records
```

### Core records

| Record | Purpose and key fields |
|---|---|
| `users` | Normalized unique email, Argon2id password hash, verification timestamp, account status, created/updated timestamps. Never store a plaintext password. |
| `user_profiles` | User display name, preferred currency/locale/time zone, and optional default saved-location ID. |
| `email_verification_records` | User, purpose, keyed OTP hash, expiry, attempt count, resend count, sent/consumed timestamps. Enforce expiry, single use, and limits in the service. |
| `user_locations` | User-owned label, country, state, district, city, locality, postal code, optional coordinates, source, and coordinates-consent timestamp. The profile's composite owner foreign key points to the default location. |
| `geocoding_cache` | HMAC-keyed autocomplete cache with normalized, attributed suggestions and a 24-hour expiry. The raw query is not persisted. |
| `trips` | Owner, origin/destination snapshots, local departure/return dates, one-way/round-trip type, traveler/room counts, budget/currency, validated preferences, and status. |
| `trip_search_executions` | Owner, HMAC idempotency/request fingerprints, validated request, aggregate status, cancellation flag, worker lease, and lifecycle timestamps. |
| `trip_search_agent_runs` | Execution, category/provider, actual agent status, safe error code, result count, persisted raw provider results, provider-query currency/party/date context, and answer. |
| `trip_search_comparisons` | One execution comparison with selected provider result indices, target currency, assumptions, and the latest budget/conversion snapshot. |
| `saved_trip_comparisons` | One owner-scoped saved-trip comparison containing result snapshots, source execution, provider context, budget assumptions/snapshot, and an optimistic version. Provider result snapshots survive source-search deletion. |
| `exchange_rate_cache` | Shared database-backed rate observations with source/quote currency, provider, rate date, fetch time, and TTL expiry. |
| `trip_search_events` | Monotonic event ID, execution, event type, safe JSON payload, and creation time. Enables authenticated SSE replay from `Last-Event-ID`. |
| `search_runs` | Trip, provider/category, request fingerprint, status, start/finish times, and safe error code. Enables partial provider failure without losing successful results. |
| `travel_options` | Search run, category, provider, normalized title/details, `price_amount`, `currency`, `price_basis`, source URL, `source_updated_at`, and `availability_status`. Store provider payload separately as untrusted JSONB when needed. |
| `trip_selections` | Trip and selected option, with the user's explicit selection timestamp. Selection is not a booking. |
| `saved_itineraries` | Trip, source execution, generated/edited status, version, timestamps, and JSON itinerary document. Optimistic version checks protect concurrent edits. |
| `itinerary_days` / `itinerary_items` | Future normalized relational form. Current itinerary document stores ordered days/items and discovery/budget snapshots in the existing JSON column. |
| `rate_limit_buckets` | HMAC-keyed request counters and expiry timestamps shared across API workers. Never store raw IP/email rate-limit keys. |
| `security_events` | Optional minimal audit events such as verification, login, logout, and rate-limit decisions. Never record passwords, OTPs, API keys, or full request bodies. |

Add ownership foreign keys and indexes for normalized email, user-owned records, trip dates/status,
search run status, and provider result lookups. Deleting a user must have a documented retention and
cascade policy. Do not persist precise geolocation unless the user explicitly opts in.

### Price and provenance rules

Every price must include its currency and basis, for example per traveler, per room/night, or full
stay. Store provider update time and source alongside the value. Do not add unlike bases or
currencies. Budget calculations must normalize traveler/room/night counts explicitly and must not
silently convert currencies; any conversion needs a named rate source and timestamp. Distinguish
live provider data, provider estimates, and AI-generated suggestions in both API schemas and UI.

## API outline

All application endpoints are versioned under `/api/v1`. The frontend uses the implemented
endpoints below; planned endpoints that do not exist are not called.

| Area | Initial endpoints |
|---|---|
| Health | `GET /health`, `GET /health/live`, `GET /health/ready`, `GET /health/integrations` |
| Authentication | `POST /auth/register`, `POST /auth/verify-email`, `POST /auth/resend-verification`, `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`, `POST /auth/password-reset/request`, `POST /auth/password-reset/confirm` |
| Profile | `GET/PATCH /users/me/profile` |
| Locations | `GET/POST /users/me/locations`, `PATCH/DELETE /users/me/locations/{location_id}`, `PUT /users/me/locations/{location_id}/default`, `POST /locations/search` |
| Trip planning | `POST /trips/plan` (synchronous; authenticated) |
| Saved trips | `POST /trips`, `GET /trips`, `GET /trips/{trip_id}`, `PUT /trips/{trip_id}/comparison`, `DELETE /trips/{trip_id}` |
| Search history | `GET /trips/search-history` |
| Search executions | `POST /trips/searches`, `GET /trips/searches/{execution_id}`, `GET /trips/searches/{execution_id}/events` (SSE), `POST /trips/searches/{execution_id}/cancel`, `PUT /trips/searches/{execution_id}/comparison` |
| Bus search | `POST /trips/{trip_id}/buses/search` (explicit unavailable response until a licensed provider is configured) |
| Place discovery | `POST /trips/{trip_id}/places/search` (Geoapify restaurants/attractions) |
| Itineraries | `POST/GET /trips/{trip_id}/itineraries`, `GET/PUT /trips/{trip_id}/itineraries/{itinerary_id}`, day regeneration, and PDF export |

`/health` and `/health/live` do not call providers. `/health/ready` checks database/configuration
and recent provider outcomes observed in this process; a recent failure marks readiness false for
five minutes. Unknown or stale provider results are reported as `unknown` and do not trigger
network requests. `/health/integrations` exposes those cached states without credentials.

Every user-owned endpoint checks ownership. Search history records only actual backend outcomes
using an HMAC request fingerprint. Search responses preserve partial successes; no endpoint reports
success-shaped dummy results. SSE is implemented for search execution progress. The comparison
endpoint validates selected indices against that search's normalized results and recalculates a
deterministic budget snapshot. Saved-trip comparison snapshots restore selections and budgets
without requiring live source results. Geoapify discovery exposes missing provider fields as null.
Bus inventory remains explicitly unavailable; itinerary editing/export is implemented with owner
checks and versioned updates.

## Phase 7 audit and implementation plan

### Pre-implementation audit findings

- Before Stage 1, `POST /trips/plan` called `run_trip_plan` synchronously. Its LangGraph model chooses the flight
  and hotel tools, and `Agent.invoke_tools` invokes model-requested tools sequentially. There is no
  execution ID, durable execution/agent state, cancellation operation, or event log.
- Existing persistence stores saved trip briefs, itinerary JSON, and minimal search history. It
  has no search execution, per-agent run, result, or replayable event tables.
- Flight and hotel tools reuse the SerpApi client, which sets a 10-second provider timeout and
  retries one transient failure. The Gemini model has a 20-second timeout. Flight search requires
  IATA codes; the request currently accepts free-form locations and asks the LLM not to guess.
  Existing outcomes contain raw provider result dictionaries, not a normalized comparison schema.
- The frontend planner calls the synchronous endpoint. Aborting its fetch stops the browser wait;
  it does not cancel server-side work.
- There are no bus or restaurant adapters, common-currency conversion, deterministic budget
  calculator, selectable comparison results, or editable itinerary workflow.
- The initial live health report (2026-11-26) is a historical baseline: it recorded flight/hotel
  SerpApi checks passing, Gemini/Geoapify/SendGrid failures, and the database before its approved
  migration. The remediation report records the migration and subsequent checks. These are
  point-in-time diagnostics, not a guarantee of current provider availability.

### Staged implementation plan and delivery

1. **Execution and SSE — complete:** persisted execution, per-agent state/results, and ordered
   event records; authenticated, owner-scoped submit/status/events/cancel endpoints; per-user
   idempotency; parallel flight/hotel agents; `Last-Event-ID` replay; and cooperative cancellation.
   The synchronous endpoint and Streamlit remain available.
2. **Existing providers — complete:** retain the raw SerpApi response and expose typed normalized
   flight/hotel fields when the provider result has recognizable data. The API includes the
   provider, source-result index, and worker completion timestamp; unavailable fields remain null.
   Currency is populated only when the result explicitly supplies an ISO code, and booking links
   are accepted only from explicit HTTPS URL fields. The planner displays normalized cards and
   keeps raw provider data expandable for traceability. No prices are converted or combined.
3. **Additional providers:** Geoapify Places is implemented for restaurant and attraction discovery
   with key-based authentication, spatial filtering, safe timeouts, attribution, and missing-field
   preservation. No Indian bus inventory API/partner was verified, so bus search explicitly reports
   unavailable until a licensed provider is contracted and configured.
4. **Comparison and budget:** add typed comparable options and selection APIs/UI. Budget arithmetic
   uses `Decimal`, explicit price basis, and same-currency amounts only; conversion requires a
   named rate source and timestamp. Estimates remain distinct from provider quotes.
5. **Itinerary:** implemented in Phase 8 with Gemini-generated day-wise suggestions, provider-place
   references, deterministic budget allocation, persisted editing/regeneration, and PDF export.
6. **Verification:** unit-test concurrency, execution ownership, idempotency, cancellation, SSE
   replay, timeouts, partial results, normalization, and budgets with mocked providers. Run live
   checks only with authorized, configured accounts and report their exact scope.

### Phase 7 stages 3–4 audit and implementation plan

Audit findings:

- Search executions persist raw flight/hotel result dictionaries in `trip_search_agent_runs`;
  normalized results are derived from those dictionaries for API responses. Result provider and
  completion timestamps are available, but provider query currency/passenger/room context is not
  persisted separately.
- Executions belong to a user, but are not linked to saved trips. There is no selection/comparison
  model or endpoint. The current SSE stream prompts the frontend to refetch the owner-scoped
  execution response.
- The planner already has trip dates, adults, children, rooms, budget currency, and selected
  travel styles. User profiles expose a preferred currency, while stored `TravelPreference` data is
  not currently loaded by the planner.
- Flight results expose a fare without reliably preserving the currency requested at tool-call
  time. Hotel results can include explicit nightly and stay-total amounts; the amount basis and
  taxes/fees must remain explicit. A missing total or currency must not be inferred.

Implementation plan:

1. Add an owner-scoped, execution-linked comparison record. Persist selected provider result
   indices, user-entered estimate assumptions, and the latest budget/conversion snapshot. Validate
   each selected index against that execution's normalized provider results.
2. Capture the currency and party/room parameters used by each provider tool call, while retaining
   the original provider result JSON unchanged. Keep existing API response fields and add
   comparison state additively.
3. Implement a deterministic `Decimal` budget service with explicit quote/estimate bases. Use a
   configurable Frankfurter/ECB-backed rate adapter only when explicitly configured; cache rates
   for a bounded TTL and mark cached-stale conversions. If no rate is available, show original
   amounts and leave mixed-currency totals incomplete. Optional food/local-transport/activity
   inputs remain “not supplied,” not zero.
4. Add owner-checked read/update endpoints and a responsive planner comparison view for sorting,
   filtering, flight/hotel selection, and a recalculated cost breakdown. Do not combine air and
   hotel prices unless both have been converted to the same target currency.
5. Test price bases, conversion/cache failures, stale rates, partial results, recalculation,
   database ownership, filters, sorting, and selection with mocked provider data; run existing CI
   checks and update the status report.

### Stage 3–4 implementation status

- Added the Alembic migration `2b7c9e6d4a10` for provider request context and one comparison record
  per search execution. Raw provider result JSON remains intact; comparison selections are stored
  as validated result indices and are returned by the existing owner-checked execution endpoint.
- Flight and hotel tools now return the currency, party size, dates, and room count used for each
  provider query. Results retain explicit currency provenance when the provider omits a currency
  and normalization must use the recorded search currency.
- Added an opt-in Frankfurter/ECB conversion adapter with bounded in-memory TTL caching. Conversion
  remains unavailable by default; original amounts are retained when a rate cannot be obtained.
  Stale rates are disclosed and prevent a final total from being reported.
- Added a deterministic `Decimal` budget calculator for selected flight/hotel quotes and explicit
  food, local transport, and activity estimates. Provider totals are not multiplied again, nightly
  hotel prices require verified dates/rooms, group estimates use their declared per-person basis,
  and included taxes/fees are informational rather than double-counted.
- The planner now provides flight/hotel sorting and filtering, selection persistence, estimate
  inputs, conversion provenance, partial/empty/error states, and a budget breakdown. Cross-currency
  price filters are scoped to a selected original currency; sorting groups currencies rather than
  ranking unlike amounts.
- Live FX/provider credentials were not used. Saved-trip-linked selections, historical snapshot
  restoration, optimistic updates, and database-shared FX caching are now implemented in Phase 8.
  PostgreSQL multi-worker verification and live deployment checks remain outstanding.

### Phase 8 implementation status

- **Saved-trip selections:** added saved-trip detail and comparison endpoints. They validate owner
  and matching trip/search details, persist normalized and raw selected results plus provider
  context and budget, preserve snapshots after source-search deletion, and reject stale versions.
  Destination coordinates selected through autocomplete are stored with saved trips.
- **Shared FX cache:** selected the existing database over adding Redis because the application
  already requires shared PostgreSQL persistence. PostgreSQL and SQLite use atomic upserts with
  configurable TTL; independent service instances share cached rates in tests. No PostgreSQL test
  service was available, so multi-worker PostgreSQL concurrency is not verified.
- **Bus search:** implemented a provider protocol and owner-scoped endpoint. No public unrestricted
  API or commercial provider agreement was verified; the configured-provider list is empty, so
  requests return an explicit unavailable state with no sample data.
- **Places:** implemented Geoapify Places discovery for restaurants and attractions. The adapter
  reads provider fields only, applies an 8-second timeout and spatial filtering, returns attribution,
  and leaves absent ratings/reviews/price/hours/URLs as null. Official docs describe key-based
  access and quotas; credentials and live access were not verified.
- **Itineraries:** configured Gemini structured generation from the saved trip, preferences,
  selected options, budget, and actual Geoapify place candidates. Named restaurants/attractions are
  accepted only when their provider IDs match discovered candidates. Python computes daily and
  overall estimates; saved JSON snapshots carry discovery/budget provenance, and owner-checked
  versioned APIs support edits, ordering, day regeneration, reopening, and PDF export.
- **UI:** saved trips reopen to selection/budget snapshots, historical status, live provider
  discovery, and saved itinerary editing/export. A saved trip needs destination coordinates for
  places/itinerary discovery.
- **Verification:** targeted API/unit tests, frontend quality checks, and SQLite migrations pass.
  No live Gemini, Geoapify, FX, or bus account was used. Production PostgreSQL concurrency and
  provider account smoke tests remain deployment blockers. Latest local verification: 126 backend
  tests passed at 88% aggregate coverage; Ruff and disposable-SQLite Alembic parity passed.
  Frontend typecheck, lint, formatting, 13 tests, and production build passed.

The execution worker uses database claims and 30-second renewable leases (heartbeat every
five seconds), so workers can recover expired jobs and SSE replay does not depend on process memory.
Recovery is at-least-once: a provider call interrupted after it began can be repeated after its
lease expires. PostgreSQL multi-worker lease behavior still needs deployment-level verification.
SQLite tests validate the schema and execution path; they are not a substitute for that production
concurrency check.

## Authentication and security decisions

- Use Argon2id password hashing and opaque, random session IDs in `Secure`, `HttpOnly`,
  appropriately `SameSite` cookies. Keep frontend and API on one origin via a reverse proxy where
  practical; otherwise configure exact allowed origins and a CSRF defense.
- Generate six-digit OTPs with a cryptographically secure random source. Store an HMAC keyed by
  `AUTH_SECRET_KEY`, never the OTP itself. Apply five-minute expiry, single-use checks, attempt
  limits, resend cooldowns, and enumeration-resistant responses.
- Store only HMACs of random session tokens; revoke sessions on logout and password reset. Use
  database-backed rate-limit buckets so limits apply across workers.
- Send email only from a configured/verified sender. Do not log email bodies, OTPs, passwords, or
  credentials.
- Keep provider credentials in server-side environment/configuration. Validate required settings at
  service startup and redact secrets from all errors/logs.
- Treat provider output as untrusted data; validate response schemas, escape/render text safely, and
  never allow provider content to change agent instructions.
- Begin with PostgreSQL-backed persisted state. Add Redis when distributed rate limiting, caching,
  or multi-worker coordination is needed; do not rely on process-local limits in a multi-instance
  deployment.

## Frontend and visual direction

The Phase 6 app uses Next.js App Router, strict TypeScript, Tailwind CSS, shadcn/ui primitives,
Framer Motion, Lucide React, React Hook Form, and Zod. Recharts is installed but not used until a
real comparison data set with compatible price units exists. The typed API client uses the
same-origin `/api/v1` rewrite, includes cookies and CSRF headers, and keeps provider keys server-side.

Implemented screens are the public landing page, sign-in, registration with OTP verification,
password reset, location onboarding/editing, user dashboard, and trip planner. Dashboard cards load
saved briefs and provider search history from the API. The trip planner submits an asynchronous execution, consumes persisted SSE progress, and renders
only agent states/results confirmed by FastAPI. Flight/hotel results show typed provider fields,
freshness, price labels, and missing-data notices alongside expandable raw responses. The legacy
synchronous endpoint remains available for Streamlit and existing clients.

The supplied designs translate to:

- Desktop: dark travel dashboard with compact navigation, prominent trip search, dense but
  scannable result cards, clear prices, and a strong primary action.
- Mobile: stacked trip cards, bottom navigation, and filter controls presented in a focused sheet.
- Results: provider/source, freshness, price basis, and availability are visible; unavailable
  capabilities are explained rather than represented with sample fares.

Use one default dark palette across the application, not mixed themes:

| Token | Default |
|---|---|
| Background | `#0B1220` |
| Surface | `#111B2B` |
| Raised surface | `#172437` |
| Primary action (cobalt/indigo) | `#5B6FF5` |
| Primary hover | `#7184FF` |
| Main text | `#F5F7FC` |
| Secondary text | `#9AA9BC` |
| Border | `#25354A` |
| Success | `#31C99B` |
| Warning/emphasis | `#F0B64C` |
| Error | `#F87171` |

Status colors are semantic accents, not alternate page themes. Keep the palette in shared CSS
variables so components do not introduce unrelated one-off colors.

## Provider boundary and rollout

The existing SerpApi flight/hotel adapters are the initial usable providers. Geoapify's Address
Autocomplete API is used for address suggestions, and its Places API is used for place discovery;
both require an account API key and usage must remain within the chosen plan. The public
OpenStreetMap Nominatim endpoint is not
used for autocomplete: its current policy explicitly prohibits autocomplete and caps usage at one
request per second. It also requires an identifying User-Agent/Referer, attribution, caching, and
avoiding personal or confidential queries. Re-evaluate the provider if the service's terms or scale
change. See the [Nominatim usage policy](https://operations.osmfoundation.org/policies/nominatim/)
and [Geoapify autocomplete API](https://apidocs.geoapify.com/docs/geocoding/address-autocomplete/).

No bus inventory provider has been selected because public documentation and an authorized
commercial integration were not verified. Restaurant/attraction discovery uses Geoapify Places;
available fields depend on the underlying provider data and remain optional. Each future provider
must implement a shared adapter contract and return normalized, source-attributed data. No booking
or payment action is in scope without explicit authorization and a verified integration.

## Phase gates

1. **Phase 0 — Audit:** complete. Existing code, tests, and configuration were reviewed.
2. **Phase 1 — Architecture/data design:** complete. Confirmed target boundaries, schema, security,
   API outline, provider boundaries, and design tokens in this document.
3. **Phase 2 — Backend API:** complete. FastAPI provides validated trip planning, health checks,
   exact-origin CORS, and an adapter over the existing agent. Authentication and persistence are
   covered in their respective completed phases.
4. **Phase 3 — Database:** complete. SQLAlchemy models, SQLite/PostgreSQL configuration, and the
   initial Alembic migration cover users, profiles, verification challenges, locations, preferences,
   trips, search history, itineraries, sessions, rate-limit buckets, and geocoding cache/consent.
5. **Phase 4 — Authentication:** complete. Argon2id passwords, one-time email OTP, SendGrid
   abstraction, opaque sessions, CSRF/origin checks, password reset, and database-backed rate
   limits are implemented and covered by tests.
6. **Phase 5 — Profile/location:** complete. User-owned profile/location CRUD, default origin
   selection, explicit coordinate consent, Geoapify autocomplete, caching, attribution, and shared
   rate limits are implemented and tested. Production startup validates PostgreSQL, auth/email,
   Gemini, SerpApi, Geoapify configuration, and HTTPS CORS origins. Readiness requires a reachable
   database at the current Alembic head; live provider credentials still need deployment smoke tests.
7. **Phase 6 — Frontend:** complete. Next.js foundations, design tokens, landing/auth/onboarding/
   dashboard/planner screens, cookie/CSRF API client, saved-trip/history integration, and frontend
   tests are implemented.
8. **Phase 7 — Search orchestration and comparison:** implemented persisted
   asynchronous execution, SSE, idempotency, ownership, cancellation, parallel flight/hotel agents,
   typed normalization, saved-trip selections, optional currency conversion, and the deterministic
   budget engine/UI. Automated provider and FX tests use mocks.
9. **Phase 8 — Saved trips, discovery, and itineraries:** implemented saved-trip comparison restore,
   optimistic version checks, shared database FX caching, provider abstractions, Geoapify place
   discovery, Gemini itinerary generation, deterministic cost allocation, owner-checked editing,
   day regeneration, and PDF export. Bus inventory is unavailable until a licensed provider is
   configured. Live Gemini, Geoapify, FX, and bus checks were not run; PostgreSQL multi-worker
   concurrency is unverified. Latest verification: 126 backend tests passed at 88% aggregate
   coverage; Ruff and disposable-SQLite Alembic parity passed. Frontend typecheck, lint, formatting,
   13 tests, and production build passed.
10. **Phases 9–12 — QA/deployment:** pending; live authorized provider smoke tests, PostgreSQL
   multi-worker verification, end-to-end tests, dependency/security checks, and production
   deployment configuration remain.

Each phase is complete only when its focused tests pass and its integrations are functional rather
than placeholders. The frontend cutover is gated on parity for the existing flight/hotel search and
explicit email action.

## Platform Transformation (Modular Multi-Modal Services & Oceanic Journey UI)

### Common Travel Search Orchestration Layer

`backend/services/` implements independent modular services coordinated by `TravelSearchOrchestrator`
(`backend/services/orchestration.py`):

- **`LocationAirportService` (`backend/services/location_airport.py`)**: Resolves city names, home
  locations, and GPS coordinates into operational regional airports using Geoapify (with safe
  `verified_directory` fallback when unavailable) and hub-tier + distance ranking (e.g., ranking
  operational regional hubs such as `IXC`/`DEL` ahead of limited fields like `LUH`), while
  preserving manual IATA overrides and saved user departure preferences.
- **`FlightSearchService` (`backend/services/flight_service.py`)**: Independent SerpApi flight
  search adapter with query validation and result deduplication.
- **`BusService` (`backend/services/bus_service.py`)**: Independent bus provider adapter and
  extensible `FutureTransportAdapter` protocol (honestly reporting `unavailable` when no licensed bus
  provider is configured).
- **`HotelDiscoveryService` (`backend/services/hotel_service.py`)**: Unified hotel discovery
  adapter returning images, ratings, check-in/out times, amenities, and verified `booking_url` /
  `provider_search_url` metadata.
- **`TravelComparisonService` (`backend/services/comparison_service.py`)**: Multi-modal flight vs
  bus comparison engine incorporating realistic airport transfer buffer disclosures, Frankfurter ECB
  regional currency conversion, and convenience insights (`cheapest`, `fastest`, `best_value`,
  `most_convenient`).
- **`RecommendationService` (`backend/services/recommendations.py`)**: Curated 12-category
  interest matching using explicit `travel_interests` and `inferred_interests`.

### Oceanic Journey Multi-Page Frontend

The Next.js App Router frontend uses the 5-color Oceanic Journey palette (`#0B6E75` Ocean Teal,
`#102A43` Midnight Navy, `#FF7A59` Warm Coral, `#F4F1EA` Warm Sand, `#D9F0E8` Soft Mint) across
light and dark modes, `Plus Jakarta Sans` + `Inter` typography, and dedicated routes:
`/`, `/search-results`, `/filters`, `/comparison`, `/hotels`, `/recommendations`, `/trips`,
`/trips/[tripId]`, `/history`, `/travellers`, `/preferences`, `/settings`, `/planner`, `/dashboard`,
`/onboarding`, `/about`, `/company`, and `/contact`.

