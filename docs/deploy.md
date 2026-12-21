# Deploy to Render

> Historical note: this file documents the earlier Docker-based setup. Production target is now native Python in [production.md](production.md). Keep the Docker files only for local/container experiments unless you explicitly need Docker again.


## Service

- Runtime: Docker
- Branch: `main`
- Dockerfile: `./Dockerfile`
- Build context: `.`
- Port: `$PORT` (Render default `10000`)
- Health check path: `/health`
- Plan: Free
- Region: Frankfurt (closest to Supabase `eu-west-1` Ireland)
- Auto-deploy: On Commit (or After CI Checks Pass)

## Environment variables

- `ENV=render`
- `API_KEYS=<NEW_API_KEY> generate a new 32+ character key and paste it directly here; do not print it.
- `DATABASE_URL_READONLY=<DATABASE_URL_READONLY>`

Do not add `DATABASE_URL_ADMIN` or `READONLY_DB_PASSWORD` to Render.
The admin URL stays on Nader's machine for migrations/seed only.

## Free behavior

- Free web service: 512 MB RAM / 0.1 CPU.
- Spins down after 15 minutes without traffic; first request can take about a minute (cold start).
- 750 free instance hours per workspace per month.
- No credit card required for the free service; if bandwidth is exceeded and no payment method is set, Render may suspend free services for the rest of the month.

## Verify after deploy

- `GET /health` → 200.
- `GET /protected/ping` without key → 401; with key → 200.
- `GET /health/db` with key → 200 (or 503 if DB is unavailable).
- Render logs: no key or `Authorization` value.

Use `python scripts/live_check.py` (reads `RENDER_API_KEY` from git-ignored `.env.render`; refuses non-`https` before a request; prints five status codes only).

## Key rotation

1. Generate a new key **without displaying it** and write it directly to git-ignored `.env.render`.
2. Update Render `API_KEYS` with the new key.
3. Redeploy.
4. Verify with `https://` and `scripts/live_check.py`.
5. Clear the clipboard. The old key is dead.

Never type keys in the terminal. Always use `https://`. If a key may have travelled in clear text, rotate it as a precaution.

## Local checks

```powershell
cd E:/AiEngineer/data-analyst-agent
$env:PYTHONPATH = $null
.\.venv311\Scripts\python.exe -c "import sys; print(sys.prefix)"
.\.venv311\Scripts\python.exe -m pip check
```

`browser-harness` is not a project dependency; it lives in the Hermes runtime venv and appeared on `sys.path` via `PYTHONPATH`. With `env -u PYTHONPATH`, `pip check` is clean.