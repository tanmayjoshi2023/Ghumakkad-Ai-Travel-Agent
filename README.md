

# ✈️ Ghumakkad AI — Intelligent AI-Powered Travel Agent

\<p align="center">
&#x20; \<strong>Plan smarter. Explore further. Travel better.\</strong>
&#x20; \<br />
&#x20; An AI-powered travel planning platform built with LangGraph, FastAPI, Next.js and Google Gemini.
\</p>

\<p align="center">
&#x20; \<a href="[https://github.com/tanmayjoshi2023/Ghumakkad-Ai-Travel-Agent](https://github.com/tanmayjoshi2023/Ghumakkad-Ai-Travel-Agent)">
&#x20;   \<img src="[https://img.shields.io/github/stars/tanmayjoshi2023/Ghumakkad-Ai-Travel-Agent?style=for-the-badge&logo=github](https://img.shields.io/github/stars/tanmayjoshi2023/Ghumakkad-Ai-Travel-Agent?style=for-the-badge\&logo=github)" alt="GitHub Stars" />
&#x20; \</a>
&#x20; \<a href="[https://github.com/tanmayjoshi2023/Ghumakkad-Ai-Travel-Agent/network/members](https://github.com/tanmayjoshi2023/Ghumakkad-Ai-Travel-Agent/network/members)">
&#x20;   \<img src="[https://img.shields.io/github/forks/tanmayjoshi2023/Ghumakkad-Ai-Travel-Agent?style=for-the-badge&logo=github](https://img.shields.io/github/forks/tanmayjoshi2023/Ghumakkad-Ai-Travel-Agent?style=for-the-badge\&logo=github)" alt="GitHub Forks" />
&#x20; \</a>
&#x20; \<a href="[https://github.com/tanmayjoshi2023/Ghumakkad-Ai-Travel-Agent/issues](https://github.com/tanmayjoshi2023/Ghumakkad-Ai-Travel-Agent/issues)">
&#x20;   \<img src="[https://img.shields.io/github/issues/tanmayjoshi2023/Ghumakkad-Ai-Travel-Agent?style=for-the-badge](https://img.shields.io/github/issues/tanmayjoshi2023/Ghumakkad-Ai-Travel-Agent?style=for-the-badge)" alt="GitHub Issues" />
&#x20; \</a>
&#x20; \<img src="[https://img.shields.io/badge/Python-3.x-blue?style=for-the-badge&logo=python](https://img.shields.io/badge/Python-3.x-blue?style=for-the-badge\&logo=python)" alt="Python" />
&#x20; \<img src="[https://img.shields.io/badge/Next.js-App%20Router-black?style=for-the-badge&logo=next.js](https://img.shields.io/badge/Next.js-App%20Router-black?style=for-the-badge\&logo=next.js)" alt="Next.js" />
&#x20; \<img src="[https://img.shields.io/badge/FastAPI-Backend-009688?style=for-the-badge&logo=fastapi](https://img.shields.io/badge/FastAPI-Backend-009688?style=for-the-badge\&logo=fastapi)" alt="FastAPI" />
&#x20; \<img src="[https://img.shields.io/badge/LangGraph-AI%20Orchestration-orange?style=for-the-badge](https://img.shields.io/badge/LangGraph-AI%20Orchestration-orange?style=for-the-badge)" alt="LangGraph" />
\</p>

---

## 🌍 Overview

**Ghumakkad AI** is an intelligent, full-stack travel planning platform designed to simplify the travel planning experience.

Instead of switching between multiple travel websites and applications, users can explore travel options, compare available choices, manage saved trips, discover places and generate personalized itineraries through one platform.

The application combines AI-powered agents with conventional backend services to provide structured travel research, provider-backed information and personalized recommendations.

The platform follows a modular architecture with a Next.js frontend, FastAPI backend, AI agent workflows and MCP integration.

## ✨ Key Features

| Feature                    | Description                                                         |
| -------------------------- | ------------------------------------------------------------------- |
| 🤖 AI Travel Assistant     | AI-powered travel research and planning                             |
| ✈️ Flight Discovery        | Search and compare available flight options                         |
| 🏨 Hotel Discovery         | Explore and compare hotel options                                   |
| 🔍 Travel Comparison       | Compare prices, durations and available provider information        |
| 🗺️ Location Discovery     | Search destinations, restaurants and attractions                    |
| 🧠 AI Itinerary Generation | Generate personalized day-wise travel itineraries                   |
| 💾 Saved Trips             | Save and reopen travel plans                                        |
| 💰 Budget Planning         | Calculate travel budgets using available quotes and estimates       |
| 🌐 Currency Conversion     | Optional exchange-rate integration                                  |
| 📄 PDF Export              | Export saved itineraries                                            |
| 🔐 Authentication          | Registration, email verification, login and password reset          |
| 📡 Live Search Updates     | Stream search execution events to the frontend                      |
| 🛡️ Security               | Session-based authentication, CSRF protection and origin validation |
| 🔌 MCP Integration         | Modular Model Context Protocol application support                  |

## 🖥️ Application Architecture

```mermaid
flowchart TD
    A[User] --> B[Next.js Frontend]
    B --> C[FastAPI Backend]
    C --> D[Authentication & Authorization]
    C --> E[Travel Search Orchestrator]
    E --> F[AI Agent Workflows]
    F --> G[Google Gemini]
    E --> H[Flight Search Provider]
    E --> I[Hotel Search Provider]
    C --> J[Geoapify Places API]
    C --> K[Currency Service]
    C --> L[(PostgreSQL Database)]
    C --> M[MCP Application]
    F --> N[Travel Recommendations]
    N --> B
```

### Technology Stack

\<details>
\<summary>\<strong>🎨 Frontend\</strong>\</summary>

- Next.js — App Router
- React
- JavaScript / TypeScript
- Modern responsive UI
- Light and dark themes
- Server-side API integration

\</details>

\<details>
\<summary>\<strong>⚙️ Backend\</strong>\</summary>

- Python
- FastAPI
- SQLAlchemy
- Alembic
- PostgreSQL
- SQLite for local development and testing
- Poetry and uv dependency management

\</details>

\<details>
\<summary>\<strong>🧠 AI & Automation\</strong>\</summary>

- LangGraph
- Google Gemini
- Agent-based travel workflows
- AI-generated itineraries
- Model Context Protocol (MCP)

\</details>

\<details>
\<summary>\<strong>🔗 External Integrations\</strong>\</summary>

- SerpApi — Travel search integration
- Geoapify — Location and places discovery
- SendGrid — Email delivery
- Frankfurter — Optional exchange-rate integration
- LangSmith — Optional AI workflow tracing

\</details>

\<details>
\<summary>\<strong>☁️ Infrastructure & Deployment\</strong>\</summary>

- GitHub
- Vercel
- Docker
- PostgreSQL
- GitHub Actions CI

\</details>

---

## 🏗️ Project Structure

```text
Ghumakkad-Ai-Travel-Agent/
│
├── agents/                 # AI agent workflows
├── backend/                # FastAPI application
│   ├── services/           # Backend business services
│   ├── dependencies.py     # Authentication and request dependencies
│   ├── main.py             # FastAPI application entry point
│   └── settings.py         # Application configuration
│
├── frontend/               # Next.js frontend
│
├── mcp_app/                # MCP application and server
│
├── migrations/             # Database migration resources
├── scripts/                # Utility and verification scripts
├── tests/                  # Automated backend tests
├── reports/                # Generated diagnostic reports
│
├── pyproject.toml
├── poetry.lock
├── uv.lock
├── requirements.txt
└── README.md
```

---

## 🚀 Getting Started

### 1. Prerequisites

Install the following before running the application:

- Python 3.x
- Node.js and npm
- Git
- PostgreSQL (for production or PostgreSQL-based local testing)
- Poetry
- uv

### 2. Clone the Repository

```bash
git clone https://github.com/tanmayjoshi2023/Ghumakkad-Ai-Travel-Agent.git

cd Ghumakkad-Ai-Travel-Agent
```

### 3. Backend Setup

Install Python dependencies:

```bash
poetry install --with dev
```

Configure your environment variables in a local `.env` file according to the application's settings.

Typical integrations may require:

```env
APP_ENV=development

DATABASE_URL=sqlite+pysqlite:///./dev.db

AUTH_SECRET_KEY=your_secure_secret

GEMINI_API_KEY=your_gemini_api_key
SERPAPI_API_KEY=your_serpapi_api_key

SENDGRID_API_KEY=your_sendgrid_api_key
SENDGRID_FROM_EMAIL=your_verified_sender_email

GEOAPIFY_API_KEY=your_geoapify_api_key
```

Additional integrations and optional settings can be configured according to `backend/settings.py`.

**Important:** Never commit `.env` files, API keys, database passwords or authentication secrets to GitHub.

### 4. Database Migration

Apply database migrations:

```bash
poetry run alembic upgrade head
```

### 5. Start the Backend

```bash
poetry run uvicorn backend.main:app --reload
```

Backend default address:

```text
http://127.0.0.1:8000
```

Interactive API documentation:

```text
http://127.0.0.1:8000/docs
```

### 6. Frontend Setup

Open another terminal:

```powershell
cd frontend

npm ci

npm run dev
```

Frontend default address:

```text
http://localhost:3000
```

Configure `BACKEND_API_ORIGIN` for the Next.js server-side rewrite target when required.

---

## 🔌 Backend API

The backend exposes versioned REST API endpoints under:

```text
/api/v1
```

Some important API capabilities include:

| Module         | Functionality                                                      |
| -------------- | ------------------------------------------------------------------ |
| Authentication | Registration, login, logout, email verification and password reset |
| Users          | Profile, preferences and traveller management                      |
| Locations      | Location search and saved locations                                |
| Trips          | Create, save and retrieve trips                                    |
| Search         | Flight and hotel search execution                                  |
| Comparison     | Compare and save travel selections                                 |
| Places         | Discover restaurants and attractions                               |
| Itineraries    | Generate, edit, regenerate and export itineraries                  |
| Currency       | Optional currency conversion                                       |
| Health         | Application health and integration status                          |

### Health Endpoints

```http
GET /health
GET /health/live
GET /health/ready
GET /health/integrations
```

### Search Execution

The platform supports persisted search execution with:

- Idempotency keys to help prevent duplicate submissions.
- Server-sent events for live execution updates.
- Event replay using `Last-Event-ID`.
- Search status and result retrieval.
- Cooperative cancellation.
- User ownership checks for execution resources.

### API Documentation

After starting the backend, visit:

`http://127.0.0.1:8000/docs`

---

## 🛡️ Security & Reliability

Security is an important part of the platform architecture.

Current backend protections include:

- Session-based authentication.
- HttpOnly and SameSite session cookies.
- CSRF protection for state-changing requests.
- Same-origin validation for sensitive requests.
- Explicit CORS origin allowlisting.
- Restricted HTTPS Vercel preview-origin matching.
- User-scoped resource access.
- Input validation for external searches.
- Idempotency support for search submissions.
- Bounded AI model iterations and tool calls.

The application also includes automated origin-security tests to verify accepted and rejected origins.

---

## 🧪 Testing & Quality Checks

Backend tests use mocked external providers wherever applicable, allowing the test suite to run without making paid API calls.

Run the backend test suite:

```powershell
poetry run python -m unittest discover -s tests -v
```

Run focused origin-security tests:

```powershell
poetry run python -m unittest tests.test_origin_security -v
```

Run lint checks:

```powershell
poetry run ruff check .
```

Check the dependency lockfile:

```powershell
uv lock --check
```

The backend test suite was verified locally with **168 passing tests** during the latest cleanup and security work.

> Test results are point-in-time results. They do not guarantee that external API providers, production credentials or deployed infrastructure are currently available.

---

## ☁️ Deployment

The application uses a multi-service deployment architecture.

The deployment configuration includes:

- Next.js frontend.
- FastAPI backend.
- MCP application service.

Vercel project configuration and service-specific build settings should be maintained in the repository's deployment configuration.

### Production Configuration

Before deployment, configure:

- Database connection.
- Authentication secrets.
- AI provider credentials.
- Travel search provider credentials.
- Email provider credentials.
- Places API credentials.
- Exact production frontend origin in backend CORS configuration.
- Correct backend API origin for frontend rewrites.

For backend container builds:

```bash
docker build -f backend/Dockerfile -t ghumakkad-api .
```

Apply migrations using the production database configuration before starting the application.

**Deployment note:** A successful frontend build does not automatically confirm that backend authentication, database connectivity or external integrations are working. Verify each service independently.

---

## 🗺️ Roadmap

- [x] FastAPI backend architecture
- [x] Next.js App Router frontend
- [x] AI-powered travel workflows
- [x] Authentication and user management
- [x] Flight and hotel discovery integrations
- [x] Saved trips and search history
- [x] Travel comparison and budget calculations
- [x] AI-generated itineraries
- [x] PDF itinerary export
- [x] MCP application integration
- [x] Origin security tests
- [x] Production multi-worker deployment verification
- [ ] Licensed bus inventory provider integration
- [ ] Expanded live provider integration testing
- [ ] Further AI recommendation improvements

---

## 🤝 Contributing

Contributions, suggestions and bug reports are welcome!

1. Fork this repository.
2. Create a feature branch.

```bash
git checkout -b feature/your-feature-name
```

3. Make your changes.
4. Run the relevant tests and quality checks.
5. Commit your changes.

```bash
git commit -m "Add: your feature description"
```

6. Push your branch.

```bash
git push origin feature/your-feature-name
```

7. Open a Pull Request.

---

## 🐛 Issues & Support

Found a bug or have an idea?

- [Report a Bug](https://github.com/tanmayjoshi2023/Ghumakkad-Ai-Travel-Agent/issues/new)
- [Request a Feature](https://github.com/tanmayjoshi2023/Ghumakkad-Ai-Travel-Agent/issues)
- [Explore the Repository](https://github.com/tanmayjoshi2023/Ghumakkad-Ai-Travel-Agent)

---

## 👨‍💻 Author

**Tanmay Joshi**

B.Tech — Computer Science and Engineering

Interested in AI Engineering, Generative AI, LLM applications and intelligent automation.

\<p align="center">
&#x20; \<a href="[https://github.com/tanmayjoshi2023](https://github.com/tanmayjoshi2023)">
&#x20;   \<img src="[https://img.shields.io/badge/GitHub-Tanmay%20Joshi-181717?style=for-the-badge&logo=github](https://img.shields.io/badge/GitHub-Tanmay%20Joshi-181717?style=for-the-badge\&logo=github)" alt="GitHub Profile" />
&#x20; \</a>
\</p>

---

## ⭐ Support the Project

If you find Ghumakkad AI interesting or useful, consider giving the repository a ⭐ on GitHub.

\<p align="center">
&#x20; \<strong>Made with ❤️ and AI to make travel planning smarter.\</strong>
&#x20; \<br />
&#x20; Happy Exploring! ✈️🌍
\</p>
