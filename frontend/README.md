# Drone Security Analyst frontend

This Next.js App Router application reads the real FastAPI responses; it
contains no mock API payloads. The initial session is loaded from
`POST /api/v1/demo/run`, and session views use the API's existing
`/api/v1/sessions/{session_id}/...` routes.

## Local development

From this directory:

```powershell
npm ci
Copy-Item .env.example .env.local
npm run dev
```

Set `NEXT_PUBLIC_API_BASE_URL` to the FastAPI origin, without `/api/v1`, for
example `http://localhost:8000`. The browser client appends the existing API
prefix. Start the API separately as documented in `../api/README.md`; its
`DRONE_SECURITY_CORS_ORIGINS` must include the exact frontend origin.

## Vercel Services

The repository-root `vercel.json` configures the frontend and FastAPI as two
services in one Vercel project. In production, leave
`NEXT_PUBLIC_API_BASE_URL` unset: the browser client then calls the same-origin
`/api/v1/...` routes. Keep the variable set to `http://localhost:8000` for
local development with a separately started FastAPI server, as shown in
`.env.example`.

The current backend uses SQLite and writes its schema and demo data to a local
database file. Vercel Functions do not provide durable writable application
storage; this configuration does not make SQLite persistent. Do not use this
deployment with real or sensitive evidence. A persistent database migration is
required before relying on stored data.

The backend currently has no authentication. This is a public simulated demo;
do not use it with real or sensitive evidence. UI provenance labels distinguish
the fixed simulated scenario from live data, and the product does not claim
live drone connectivity or real object detection.
