# ✈️ Ghumakkad AI — Intelligent AI-Powered Travel Agent

<p align="center">
  <strong>Plan smarter. Explore further. Travel better.</strong>
  <br />
  An AI-powered travel planning platform built with LangGraph, FastAPI, Next.js and Google Gemini.
</p>

<p align="center">
  <a href="https://github.com/tanmayjoshi2023/Ghumakkad-Ai-Travel-Agent">
    <img src="https://img.shields.io/github/stars/tanmayjoshi2023/Ghumakkad-Ai-Travel-Agent?style=for-the-badge&logo=github" alt="GitHub Stars" />
  </a>
  <a href="https://github.com/tanmayjoshi2023/Ghumakkad-Ai-Travel-Agent/network/members">
    <img src="https://img.shields.io/github/forks/tanmayjoshi2023/Ghumakkad-Ai-Travel-Agent?style=for-the-badge&logo=github" alt="GitHub Forks" />
  </a>
  <a href="https://github.com/tanmayjoshi2023/Ghumakkad-Ai-Travel-Agent/issues">
    <img src="https://img.shields.io/github/issues/tanmayjoshi2023/Ghumakkad-Ai-Travel-Agent?style=for-the-badge" alt="GitHub Issues" />
  </a>
  <img src="https://img.shields.io/badge/Python-3.x-blue?style=for-the-badge&logo=python" alt="Python" />
  <img src="https://img.shields.io/badge/Next.js-App%20Router-black?style=for-the-badge&logo=next.js" alt="Next.js" />
  <img src="https://img.shields.io/badge/FastAPI-Backend-009688?style=for-the-badge&logo=fastapi" alt="FastAPI" />
  <img src="https://img.shields.io/badge/LangGraph-AI%20Orchestration-orange?style=for-the-badge" alt="LangGraph" />
</p>

---

## 🌍 Overview

**Ghumakkad AI** is an intelligent, full-stack travel planning platform designed to simplify travel planning.

Users can explore travel options, compare flights and hotels, manage saved trips, discover places and generate personalized itineraries through one platform.

The platform combines AI-powered agents with conventional backend services to provide structured travel research, provider-backed information and personalized recommendations.

## ✨ Key Features

| Feature | Description |
|---|---|
| 🤖 AI Travel Assistant | AI-powered travel research and planning |
| ✈️ Flight Discovery | Search and compare flight options |
| 🏨 Hotel Discovery | Explore and compare hotel options |
| 🔍 Travel Comparison | Compare prices, durations and provider information |
| 🗺️ Location Discovery | Discover destinations, restaurants and attractions |
| 🧠 AI Itinerary Generation | Generate personalized day-wise itineraries |
| 💾 Saved Trips | Save and reopen travel plans |
| 💰 Budget Planning | Calculate budgets using available quotes and estimates |
| 🌐 Currency Conversion | Optional exchange-rate integration |
| 📄 PDF Export | Export saved itineraries |
| 🔐 Authentication | Registration, email verification, login and password reset |
| 📡 Live Search Updates | Stream search execution events |
| 🛡️ Security | Session authentication, CSRF and origin validation |
| 🔌 MCP Integration | Model Context Protocol application support |

## 🖥️ Architecture

```mermaid
flowchart TD
    A[User] --> B[Next.js Frontend]
    B --> C[FastAPI Backend]
    C --> D[Authentication]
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

## 🛠️ Technology Stack

<details>
<summary><strong>🎨 Frontend</strong></summary>

- Next.js App Router
- React
- JavaScript / TypeScript
- Responsive UI
- Light and dark themes

</details>

<details>
<summary><strong>⚙️ Backend</strong></summary>

- Python
- FastAPI
- SQLAlchemy
- Alembic
- PostgreSQL
- SQLite for local development and tests
- Poetry and uv

</details>

<details>
<summary><strong>🧠 AI & Automation</strong></summary>

- LangGraph
- Google Gemini
- AI agent workflows
- Model Context Protocol (MCP)

</details>

<details>
<summary><strong>🔗 External Integrations</strong></summary>

- SerpApi — Travel search
- Geoapify — Places and location discovery
- SendGrid — Email delivery
- Frankfurter — Optional currency conversion
- LangSmith — Optional AI tracing

</details>

<details>
<summary><strong>☁️ Infrastructure</strong></summary>

- GitHub
- Vercel
- Docker
- PostgreSQL
- GitHub Actions

</details>

## 🏗️ Project Structure

```text
Ghumakkad-Ai-Travel-Agent/
│
├── agents/                 # AI agent workflows
├── backend/                # FastAPI application
│   ├── services/           # Backend business services
│   ├── dependencies.py
│   ├── main.py
│   └── settings.py
│
├── frontend/               # Next.js frontend
├── mcp_app/                # MCP application and server
├── migrations/             # Database migrations
├── scripts/                # Utility scripts
├── tests/                  # Automated tests
├── reports/                # Diagnostic reports
│
├── pyproject.toml
├── poetry.lock
├── uv.lock
├── requirements.txt
└── README.md
```

## 🚀 Getting Started

### Prerequisites

- Python 3.x
- Node.js and npm
- Git
- Poetry
- uv
- PostgreSQL for production

### 1. Clone the Repository

```bash
git clone https://github.com/tanmayjoshi2023/Ghumakkad-Ai-Travel-Agent.git

cd Ghumakkad-Ai-Travel-Agent
```

### 2. Backend Setup

```bash
poetry install --with dev
```

Configure a local `.env` file with the required application settings.

Example configuration:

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

Additional optional settings are available in the backend configuration.

**Never commit `.env` files, API keys, database passwords or authentication secrets.**

### 3. Database Migration

```bash
poetry run alembic upgrade head
```

### 4. Start the Backend

```bash
poetry run uvicorn backend.main:app --reload
```

Backend:

`http://127.0.0.1:8000`

Interactive API documentation:

`http://127.0.0.1:8000/docs`

### 5. Start the Frontend

Open another terminal:

```powershell
cd frontend
npm ci
npm run dev
```

Frontend:

`http://localhost:3000`

Configure `BACKEND_API_ORIGIN` for the Next.js server-side rewrite target when required.

## 🔌 Backend API

The backend exposes versioned REST APIs under:

```text
/api/v1
```

| Module | Functionality |
|---|---|
| Authentication | Registration, login, logout and verification |
| Users | Profiles, preferences and traveller management |
| Locations | Location search and saved locations |
| Trips | Create, save and retrieve trips |
| Search | Flight and hotel search execution |
| Comparison | Compare and save travel selections |
| Places | Restaurant and attraction discovery |
| Itineraries | Generate, edit and export itineraries |
| Currency | Optional currency conversion |
| Health | Application and integration health |

### Health Endpoints

```http
GET /health
GET /health/live
GET /health/ready
GET /health/integrations
```

### Search Execution

The platform supports:

- Persisted search execution.
- Idempotency keys.
- Server-sent events for live updates.
- Event replay using `Last-Event-ID`.
- Search status and result retrieval.
- Cooperative cancellation.
- User ownership checks.

## 🛡️ Security & Reliability

Current backend protections include:

- Session-based authentication.
- HttpOnly and SameSite session cookies.
- CSRF protection.
- Same-origin validation.
- Explicit CORS origin allowlisting.
- Restricted HTTPS Vercel preview-origin matching.
- User-scoped resource access.
- Input validation for external searches.
- Bounded AI model iterations and tool calls.

Automated origin-security tests verify accepted and rejected origins.

## 🧪 Testing & Quality Checks

Run backend tests:

```powershell
poetry run python -m unittest discover -s tests -v
```

Run origin-security tests:

```powershell
poetry run python -m unittest tests.test_origin_security -v
```

Run lint checks:

```powershell
poetry run ruff check .
```

Check the uv lockfile:

```powershell
uv lock --check
```

**Latest recorded local verification:** 168 backend tests passed during the cleanup and security work.

Test results are point-in-time results and do not guarantee live provider or production availability.

## ☁️ Deployment

The application uses a multi-service deployment architecture:

- Next.js frontend
- FastAPI backend
- MCP application service

Vercel project configuration and service-specific build settings should be maintained in the repository's deployment configuration.

Before production deployment, configure:

- Database connection
- Authentication secrets
- AI provider credentials
- Travel search credentials
- Email provider credentials
- Places API credentials
- Exact production frontend origin in backend CORS configuration
- Correct backend API origin for frontend rewrites

Backend Docker build:

```bash
docker build -f backend/Dockerfile -t ghumakkad-api .
```

Apply database migrations before starting the production application.

Production deployment, database connectivity and external provider availability must be verified independently.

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
- [x] Origin-security tests
- [ ] Production multi-worker deployment verification
- [ ] Licensed bus inventory provider integration
- [ ] Expanded live provider testing
- [ ] Further AI recommendation improvements

## 🤝 Contributing

Contributions, suggestions and bug reports are welcome!

1. Fork this repository.
2. Create a feature branch:

```bash
git checkout -b feature/your-feature-name
```

3. Make your changes and run relevant tests.
4. Commit your changes:

```bash
git commit -m "Add: your feature description"
```

5. Push your branch:

```bash
git push origin feature/your-feature-name
```

6. Open a Pull Request.

## 🐛 Issues & Support

- [Report a Bug](https://github.com/tanmayjoshi2023/Ghumakkad-Ai-Travel-Agent/issues/new)
- [Request a Feature](https://github.com/tanmayjoshi2023/Ghumakkad-Ai-Travel-Agent/issues)
- [Explore the Repository](https://github.com/tanmayjoshi2023/Ghumakkad-Ai-Travel-Agent)

## 👨‍💻 Author

**Tanmay Joshi**

B.Tech — Computer Science and Engineering

Interested in AI Engineering, Generative AI, LLM applications and intelligent automation.

<p align="center">
  <a href="https://github.com/tanmayjoshi2023">
    <img src="https://img.shields.io/badge/GitHub-Tanmay%20Joshi-181717?style=for-the-badge&logo=github" alt="GitHub Profile" />
  </a>
</p>

---

## ⭐ Support the Project

If you find Ghumakkad AI interesting or useful, consider giving the repository a ⭐ on GitHub.

<p align="center">
  <strong>Made with ❤️ and AI to make travel planning smarter.</strong>
  <br />
  Happy Exploring! ✈️🌍
</p>
