# IncidentIQ — Autonomous AI Incident Investigation & SRE Copilot

IncidentIQ is a full-stack AI Site Reliability Engineering (SRE) platform that automates incident triage, hypothesis testing, telemetry correlation, and evidence-cited post-mortem generation—paired with a real-time observability dashboard and a Hybrid RAG Voice & Chat Assistant.

> **Live Demo:** Replace with your Render URL (`https://incidentiq-zzx8.onrender.com/`) after deploying, and add it to your GitHub repo **About → Website**.

---

## Architecture Overview

```mermaid
flowchart LR
    UI["React + TypeScript SPA<br/>(Dashboard, Sparklines, Logs, Voice Copilot)"]
    API["FastAPI + Security Layer<br/>(Guardrails, Rate Limits, X-Admin-Key)"]
    SSE["SSE Stream Queue<br/>(Live Events + Replay)"]
    Graph["LangGraph Investigation Agent<br/>Triage -> Hypothesis -> Investigator -> Synthesizer"]
    Tools["Read-Only Diagnostic Tools<br/>(inspect_logs, inspect_metrics, inspect_deployments)"]
    RAG["Hybrid RAG Retriever<br/>(Runbook Knowledge Base)"]
    LLM["Gemini 2.5 Flash & Mistral AI"]
    DB[("PostgreSQL / SQLite<br/>(SQLAlchemy Async)")]

    UI -->|REST + SSE| API
    API --> SSE
    API --> Graph
    API --> RAG
    Graph --> Tools
    Graph --> RAG
    Graph --> SSE
    Tools --> DB
    RAG --> DB
    Graph --> LLM
    API --> LLM
    API --> DB
```

---

## Key Features

### 1. Autonomous Multi-Stage Investigation (LangGraph + FastAPI)
- **4-Stage Agent Pipeline:** `Triage` → `Hypothesis` → `Investigator` (tool execution loop) → `Synthesizer`.
- **Confidence-Based Early Stop:** Halts extra diagnostic tool passes once root-cause confidence is sufficiently established.
- **Read-Only Diagnostic Tools:** `inspect_logs`, `inspect_metrics`, and `inspect_deployments` with threshold anomaly detection and full database audit logging (`ToolExecution`, `Hypothesis`, `EvidenceItem`).
- **Real-Time SSE Streaming & Replay:** Live step-by-step progress pushed over Server-Sent Events (`/incidents/{run_id}/stream`) with buffered replay on reconnect.

### 2. Interactive SRE Dashboard (React + TypeScript + Vite)
- **Incidents Console:** KPI summary cards, search & severity/status filters, clickable alert payload previews, timestamps, past run history expansion, and 12 one-click sample failure scenarios.
- **Live Investigation View:** 4-stage live progress stepper, hypothesis confidence cards with supporting/refuting evidence, SVG metric trend sparklines, structured log terminal, deployment diff viewer, and copy/download Markdown post-mortems.
- **Runbooks Explorer:** Searchable runbooks, architecture docs, and post-mortems synced automatically on startup, with Read-Only guard mode and masked passcode unlock for uploads/deletions.
- **Light & Dark Themes:** Opens in clean light mode by default with a one-click header toggle for dark mode.

### 3. Hybrid RAG Voice & Chat Assistant
- Powered by **Mistral AI** with automatic **Gemini fallback** on rate/quota errors.
- Grounded in retrieved **Runbooks** plus live **incident context, ServiceMetric summaries, and recent deployments**.
- Draggable, maximizable, and minimizable UI panel with **Web Speech API** voice input/output and clickable source chips.

### 4. Public-Ready AI Security & Hardening
- **Prompt-Injection & Secret/PII Guardrails:** Blocks prompt-injection patterns and redacts API keys, JWTs, bearer tokens, emails, and inline secrets across incident creation (`POST /incidents/`), runbook uploads (`POST /runbooks/`), and assistant questions (`POST /assistant/ask`).
- **Admin Passcode Enforcement (`X-Admin-Key`):** Constant-time validation (`ADMIN_PASSCODE`) protects destructive routes (`DELETE /incidents/{id}`, `POST /runbooks/`, `DELETE /runbooks/{id}`) backed by a masked frontend passcode modal.
- **Per-IP Rate Limiting & Duplicate-Run Guard:** Sliding-window per-IP limits on incident creation, investigation triggers, and assistant Q&A (`429` + `Retry-After`), plus concurrency protection returning any already-active investigation `run_id`.
- **DB Health Readiness:** `GET /health` executes `SELECT 1` and returns HTTP `503` if the database is unreachable.

---

## Repository Layout

```text
IncidentIQ/
├── backend/
│   ├── app/
│   │   ├── api/v1/endpoints/     # incidents.py, runbooks.py, assistant.py, streams.py
│   │   ├── core/                 # config.py, database.py, guardrails.py, llm_client.py, rate_limit.py, security.py
│   │   ├── db/                   # SQLAlchemy models & startup runbook/telemetry seeders
│   │   ├── graph/                # LangGraph workflow, state, SSE event_queue, agent nodes & tools
│   │   ├── rag/                  # Hybrid retriever
│   │   ├── schemas/              # Pydantic request/response schemas
│   │   └── main.py               # FastAPI app, lifespan seeding, /health, SPA static serving
│   ├── tests/
│   │   └── test_api_and_workflow.py
│   ├── .env.example
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/           # AdminPasscodeModal, ConfirmModal, IncidentForm, VoiceAssistant
│   │   ├── hooks/                # useInvestigationSSE.ts
│   │   ├── pages/                # IncidentList, InvestigationView, RunbooksPage
│   │   ├── api.ts                # Axios client + X-Admin-Key session helpers
│   │   ├── App.tsx               # Top navigation, theme toggle, routes
│   │   └── index.css             # Design tokens & light/dark styles
│   ├── index.html
│   └── package.json
├── Dockerfile                    # Multi-stage build: Vite dist -> FastAPI static runtime
├── docker-compose.yml            # PostgreSQL 16 + IncidentIQ app container
└── render.yaml                   # Render Blueprint (Web Service + Managed PostgreSQL)
```

---

## Environment Variables

Copy `backend/.env.example` to `backend/.env` for local development:

| Variable | Required | Description |
|---|---|---|
| `DATABASE_URL` | Yes | Async SQLAlchemy URL (`postgresql+asyncpg://...` or `sqlite+aiosqlite:///./incidentiq.db`) |
| `GEMINI_API_KEY` | Yes | Google Gemini API key for investigation workflow & fallback chat |
| `MISTRAL_API_KEY` | Recommended | Mistral API key for the RAG Voice & Chat Assistant |
| `MISTRAL_MODEL` | Optional | Defaults to `mistral-small-latest` |
| `ADMIN_PASSCODE` | Recommended | Enables `X-Admin-Key` protection on delete and runbook upload routes |
| `AUTO_SEED_ON_STARTUP` | Optional | `true` to sync default runbooks & canonical demo telemetry on boot |
| `ALLOWED_ORIGINS` | Optional | Comma-separated CORS origins (defaults to `*`; restrict in production) |

---

## Running Locally

### 1. Start the Backend
```bash
cd backend
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```
API docs are available at `http://localhost:8000/docs`.

### 2. Start the Frontend
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`. The Vite dev server proxies `/incidents`, `/runbooks`, `/assistant`, and `/health` to `http://localhost:8000`.

---

## Docker & Render Deployment

### Run with Docker Compose (App + PostgreSQL 16)
```bash
docker compose up --build
```
Serves both the API and compiled React SPA at `http://localhost:8000`.

### Deploy on Render
[render.yaml](render.yaml) and [Dockerfile](Dockerfile) package the compiled Vite frontend inside `backend/static` so a single FastAPI container serves everything:
1. Push your repository to GitHub (`main`).
2. Create a **Blueprint** or **Docker Web Service** on Render pointing to `Dockerfile` (with health check `/health`).
3. Configure `GEMINI_API_KEY`, `MISTRAL_API_KEY`, `ADMIN_PASSCODE`, and `ALLOWED_ORIGINS` in Render's Environment tab.

---

## Verification & Tests

Run the frontend typecheck & production build:
```bash
cd frontend
npx tsc --noEmit
npm run build
```

Run the backend `pytest` integration suite (10 tests covering CRUD, SSE streaming, Hybrid RAG, Mistral/Gemini fallback, `ADMIN_PASSCODE`, prompt-injection/PII guardrails, rate limiting, duplicate-run prevention, early-stop logic, and `/health`):
```bash
cd backend
pytest -v tests/test_api_and_workflow.py
```

---

## Core API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | Service & database (`SELECT 1`) readiness check |
| `GET` / `POST` | `/incidents/` | List or create incidents (with guardrail & length validation) |
| `GET` / `DELETE` | `/incidents/{incident_id}` | Fetch incident detail/runs or delete (`X-Admin-Key`) |
| `POST` | `/incidents/{incident_id}/investigate` | Start LangGraph investigation (duplicate-run & rate-limit guarded) |
| `GET` | `/incidents/{run_id}/stream` | Stream real-time investigation progress via SSE |
| `GET` | `/incidents/runs/{run_id}` | Fetch stored run state, hypotheses, evidence, and tool traces |
| `GET` / `POST` | `/runbooks/` | Search/list runbooks or upload Markdown runbooks (`X-Admin-Key`) |
| `DELETE` | `/runbooks/{runbook_id}` | Delete a runbook (`X-Admin-Key`) |
| `POST` | `/assistant/ask` | Hybrid RAG Voice & Chat Q&A endpoint |
