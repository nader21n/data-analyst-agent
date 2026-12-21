# Production (Render, native Python)

Status: production runbook. Deploy/verify is a human Render action; no secrets are stored here.

## Target

- Python 3.11 (match `.venv311`).
- Native Python on Render, not Docker.
- Build: `pip install -r requirements.txt`
- Start: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Health check: `/health`
- No `--reload`.
- Free tier: 512 MB / 0.1 CPU, spins down after idle; cold start ~1 minute.
- Keep the same region for app, Redis, and database when possible.

## Environment variables

Set these in Render. Do not commit values.

| Variable | Value / note |
|---|---|
| `ENV` | `render` |
| `API_KEYS` | New 32+ char key; rotate old if exposed. Comma-separated if multiple. |
| `DATABASE_URL_READONLY` | Read-only DB URL only. Never add `DATABASE_URL_ADMIN` or `READONLY_DB_PASSWORD`. |
| `REDIS_URL` | Managed Redis URL. Use provider's exact URL; `rediss://` if TLS. Needed for distributed rate limits. |
| `LANGFUSE_PUBLIC_KEY` | Langfuse public key. |
| `LANGFUSE_SECRET_KEY` | Langfuse secret key. |
| `LANGFUSE_BASE_URL` | `https://us.cloud.langfuse.com` for Cloud. |
| `GROQ_API_KEY` | Optional if using Groq. |
| `GOOGLE_API_KEY` | Optional if using Google backup. |
| `LLM_PRIMARY_PROVIDER` | `groq` or `google`; defaults Groq. |
| `LLM_BACKUP_PROVIDER` | Must differ from primary; defaults Google. |

Both `GROQ_API_KEY` and `GOOGLE_API_KEY` may be set; the app uses the primary and falls back on timeout/429/5xx. If neither is set, `/ask` returns 503 while `/health` still works.

## Deploy

1. Render dashboard → New Web Service → connect the repo.
2. Branch: `main`.
3. Runtime: Python (native), not Docker.
4. Build: `pip install -r requirements.txt`.
5. Start: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.
6. Health check path: `/health`.
7. Add the env vars above. Do not paste secrets into this document or chat.
8. Deploy. If the current service is Docker, changing runtime may require creating/replacing the service; keep the old service until the new one is green, then delete it if desired.
9. Check logs for `Application startup complete` and no key/`Authorization` values.

## Verify

From local:

```powershell
cd E:/AiEngineer/data-analyst-agent
env -u PYTHONPATH .\.venv311\Scripts\python.exe scripts/live_check.py
```

Expected five statuses: `/health` 200, `/protected/ping` 401 without key / 200 with key, `/health/db` 401 without key / 200 with key.

Then ask a real question on the live URL with a valid key. Expected:

- `200` + `status: OK` + rows → DB/schema/data and LLM path work.
- `503 Schema context is unavailable` → DB URL/read-only role/schema or old code.
- `503 LLM is not configured` → provider key not set on Render.
- `429` → rate limit working; wait `Retry-After`.

Check Langfuse → Traces for `ask`. Check six rapid `/ask` requests for 429; with Redis the limit is shared, without Redis it is per worker.

## Troubleshooting

- 401: `API_KEYS` on Render does not match the key used; do not print keys.
- 503 schema: read-only role/schema/data; `/health/db` only proves DB connection, not full data.
- 503 LLM: no provider key on Render.
- 429: expected rate limit; with Redis it is shared across workers.
- Cold start: first request may take ~60 seconds; retry once.
- Redis TLS: use `rediss://` if provider requires; do not use `localhost`.
- Logs: no keys, no Authorization headers.

## Rollback

- Deploy the previous successful Render build.
- Revert only the env var that caused the issue; keep `DATABASE_URL_READONLY` read-only.
- If schema/data changed, use the DB migration/rollback plan separately; app deploy is not a DB migration.
