# IncidentIQ

## Overview

IncidentIQ is a fully‑featured incident‑investigation platform.
- **Backend** – FastAPI (Python) with LangGraph workflow, PostgreSQL, Server‑Sent Events (SSE) for live progress.
- **Frontend** – React + Vite (TypeScript) UI that creates incidents, starts investigations, and streams live events.

## Repository layout
```
backend/               # FastAPI backend (already functional)
frontend/              # React UI (added in Phase 5)
  src/
    api.ts               # Axios wrapper for backend endpoints
    components/         # UI components (IncidentForm)
    hooks/              # useInvestigationSSE hook (SSE handling)
    pages/              # IncidentList & InvestigationView pages
    App.tsx, main.tsx   # App entry point & router
    index.css           # Basic styling
    index.html          # HTML host page
vite.config.ts          # Proxy to backend (localhost:8000)
package.json            # npm dependencies
```

## Getting started (local development)

### Prerequisites
- **Python 3.12+** with the backend dependencies installed (see `backend/requirements.txt`).
- **Node.js 20+** with npm.
- **PostgreSQL** instance (the backend uses the `DATABASE_URL` from `.env`).

### 1. Start the backend
```bash
cd backend
uvicorn app.main:app --reload   # runs on http://localhost:8000
```
The FastAPI docs are available at `http://localhost:8000/docs`.

### 2. Install and run the frontend
```bash
cd ../frontend
npm install            # installs React, Vite, Axios, etc.
npm run dev            # starts Vite dev server (http://localhost:5173)
```
The Vite proxy forwards any request beginning with `/incidents` or `/health` to the FastAPI server, so CORS is not an issue.

### 3. Use the UI
1. Open `http://localhost:5173`.
2. Click **Create Incident** → fill the form → submit.
3. In the incident table click **Investigate** → the UI navigates to the investigation view.
4. You will see a live timeline of events (triage, hypothesis, tool execution, …) followed by the final post‑mortem report once the LangGraph workflow finishes.

## Production build
```bash
npm run build   # creates a static `dist/` folder
```
You can serve the static files with any web server (nginx, Caddy, etc.) and point the API proxy to the deployed FastAPI service.

## Docker compose (optional)
A sample `docker-compose.yml` can be added to spin up the backend, frontend and a PostgreSQL database together. It would look like:
```yaml
version: "3.9"
services:
  db:
    image: postgres:15-alpine
    environment:
      POSTGRES_USER: incident_user
      POSTGRES_PASSWORD: secret
      POSTGRES_DB: incidentiq
    volumes:
      - pgdata:/var/lib/postgresql/data
  backend:
    build: ./backend
    env_file: .env
    ports:
      - "8000:8000"
    depends_on:
      - db
  frontend:
    build: ./frontend
    ports:
      - "80:80"
    depends_on:
      - backend
volumes:
  pgdata:
```

## Next steps (Phase 6)
- Add authentication (JWT/OAuth2) to protect the API.
- Implement pagination / filtering on the incident list.
- Write end‑to‑end tests with Cypress or Playwright.
- Deploy to a cloud provider (Render, Fly.io, GCP Cloud Run, etc.).

---

*All core functionality—incident creation, investigation execution, live SSE streaming, and final post‑mortem rendering—is now complete.*
