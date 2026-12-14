# Drone Security Analyst API

This is a **public simulated demo API** backed by SQLite for local development
or PostgreSQL for deployment, and deterministic monitoring/analyst services. The demo scenario is
authored data marked `SIMULATED`; it does not connect to a drone or provide real
object detection, and the API does not accept video uploads.

There is no authentication in this phase. Do not deploy this API with real,
private, or otherwise sensitive evidence. Add an approved authentication and
authorization design before using real data or exposing protected records.

Run locally from the repository root:

```powershell
python -m uvicorn api.main:app --reload
```

By default, browser requests are allowed only from `http://localhost:3000` and
`http://127.0.0.1:3000`. Set `DRONE_SECURITY_CORS_ORIGINS` to a comma-separated
list of exact frontend origins for another deployment, for example:

```text
DRONE_SECURITY_CORS_ORIGINS=https://your-frontend.example
```

Wildcard origins are rejected. The local SQLite database location continues
to use `DRONE_SECURITY_DB`. Set `DATABASE_URL` to a persistent PostgreSQL
connection string for deployment. On Vercel, the API refuses to use local
SQLite and requires `DATABASE_URL`; it never falls back to temporary storage.
A Supabase transaction-pooler URL is suitable for the Vercel serverless
runtime. Add it only as a Vercel environment variable and never commit it.

All application endpoints use `/api/v1`:

- `GET /health/live`, `GET /health/ready`
- `POST /demo/run`
- `GET /sessions/{session_id}`, `GET /sessions/{session_id}/overview`
- `GET /sessions/{session_id}/incidents`
- `GET /sessions/{session_id}/incidents/{incident_id}`
- `GET /sessions/{session_id}/frames`
- `GET /sessions/{session_id}/alerts`
- `POST /sessions/{session_id}/alerts/{alert_id}/acknowledge`
- `POST /sessions/{session_id}/analyst/query`
- `GET /sessions/{session_id}/report`

Session-scoped data responses include `source_type` so clients can retain
provenance context. The API reuses the existing repository and services; it
does not port or duplicate the security rules.

## Vercel deployment

The root `vercel.json` routes the frontend and API as services in one Vercel
project; the frontend client uses same-origin `/api/v1/...` requests. Set
`DATABASE_URL` for the backend service. If the project must be split into two
Vercel projects, set `NEXT_PUBLIC_API_BASE_URL` to the backend's public origin
on the frontend and set `DRONE_SECURITY_CORS_ORIGINS` to the frontend's exact
origin on the backend. The separate Streamlit application and its SQLite
behavior remain unchanged.
