# ReliefOps AI operations console

The React + TypeScript web client consumes the authenticated FastAPI API. It does not call Nexus directly. Backend permissions and safety checks remain authoritative; hiding a control in the browser is not an authorization boundary.

## Run locally

Use Node.js 20.19 or later. Start the backend at `http://127.0.0.1:8000`, then run:

```powershell
cd frontend
npm install
npm run dev
```

The default API is `http://127.0.0.1:8000/api/v1`. To use another local API, copy `.env.example` to `.env.local` and set `VITE_API_BASE_URL` before starting Vite. The backend CORS allow-list must include the browser origin.

Sign in with an administrator or coordinator account created through the backend's bootstrap/provisioning flow. Viewers have read-only controls. The bearer token is held in session-scoped browser storage and is cleared on sign out or when the API rejects it.

## Included screens

- Situation overview with priority counts, resource readiness, AI configuration state and coordinator-verified location links.
- Text, image and audio intake; text normalization; image analysis; audio transcription; duplicate candidate checks.
- Pending duplicate review with explicit confirm/keep-separate decisions.
- Resource inventory, status changes and append-only status history.
- Code-calculated dispatch candidates, AI explanation/assumptions/risks, and an explicit review/confirmation step before approval.
- Situation summaries, generated field audio playback and shift handovers.
- Administrator-only account creation and activation controls, plus account password change.

## Build

```powershell
npm run build
```

The production build is written to `dist/`. Production deployment needs HTTPS, a trusted same-origin/session strategy, restrictive security headers, monitoring and a separate application security review.
