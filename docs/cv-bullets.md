# CV bullets (truthful, PR #12)

- Built a LangGraph text-to-SQL workflow with fail-closed SQL guard execution, bounded repair, bounded retry, explicit truncation, and `/ask` + `/ask/stream` APIs.
- Implemented a READ ONLY Postgres executor with N+1 row cap (200), statement timeout, truncation detection, and error mapping; verified against a live 969,282-row database.
- Added a guard corpus evaluator (122 attack / 58 valid cases, 0 failures) and production hardening (health/readiness, security headers, 16 KiB body limit, no-store responses).
- Tested graph control flow with fakes and real DB integration paths; documented known gaps (rate limiting, Langfuse, human approval) rather than claiming them done.
