# Final demo (live)

Live app: `https://data-analyst-agent-qchd.onrender.com`

This is a docs + commands demo, not a video. No secrets are in this file.

## 1) Automated demo check

```powershell
cd E:/AiEngineer/data-analyst-agent
env -u PYTHONPATH .\.venv311\Scripts\python.exe scripts/demo_check.py
```

Expected:

```text
GET /health: status=200 expected=200 OK
GET /protected/ping no key: status=401 expected=401 OK
GET /protected/ping with key: status=200 expected=200 OK
GET /health/db no key: status=401 expected=401 OK
GET /health/db with key: status=200 expected=200 OK
POST /ask status 200
POST /ask status_field TRUNCATED
DEMO_OK
```

`TRUNCATED` is expected for a broad `countries` query; the result is capped at 201 rows.

The script reads `RENDER_API_KEY` from git-ignored `.env.render` and never prints it.

## 2) Manual demo

Use PowerShell, with the API key only in the terminal variable — not in chat/docs.

```powershell
$apiKey = 'PASTE_KEY_HERE'
$body = @{ question = 'countries' } | ConvertTo-Json
Invoke-RestMethod -Uri 'https://data-analyst-agent-qchd.onrender.com/ask' -Method Post -ContentType 'application/json' -Headers @{ Authorization = "Bearer $apiKey" } -Body $body | ConvertTo-Json -Depth 5
```

Expected: `status` `OK` or `TRUNCATED`, plus `sql`, `rows`, `repairs`, `error: null`.

For a smaller result, ask something specific, e.g. a country/indicator query, or accept truncation.

## 3) Rate limit demo

`/ask` allows 5 requests per 60 seconds per client IP. Send six quick `/ask` calls; the 6th should be `429` with `Retry-After`.

Important: production currently has **no Redis**, so this is **in-memory per instance**. Restart or redeploy resets it; multiple instances are not shared.

## 4) Langfuse

Open Langfuse → Traces and look for `ask`. The live `/ask` should create a trace if Langfuse keys are set on Render.

## 5) Troubleshooting

- `429`: rate limit; wait `Retry-After`.
- `401`: API key mismatch/empty; do not paste the key here.
- `503 Schema context is unavailable`: DB/read-only/schema issue or old deploy.
- `503 LLM is not configured`: provider key not set on Render or old deploy.
- `503 Rate limiter unavailable`: Redis misconfigured; currently production has no Redis, so this should not occur after removal.
- Cold start: free Render may take ~60s on first request.

## Known gaps / demo notes

- No human approval workflow.
- `/ask` returns raw rows (not formatted report).
- No distributed rate limiting (in-memory per instance).
- No video demo; docs + commands only.
