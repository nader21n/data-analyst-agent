# Deploy to Render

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