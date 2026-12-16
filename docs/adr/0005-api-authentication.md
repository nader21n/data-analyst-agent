# ADR 0005: API authentication

Status: accepted for PR #7

## Context

The analyst agent exposes HTTP endpoints that read or query data. The current
routes are `/health`, `/health/db`, and `/protected/ping`; the future `/ask`
endpoint must use the same gate. The app needs a small, deployable API-key gate
without adding an identity provider or a database of users in Phase 2.

Supabase already hosts the database, but the agent is a separate client. The
app must fail closed when keys are missing or misconfigured, and it must not
leak keys through logs or responses.

## Decision

- Accept `Authorization: Bearer <key>` only. The scheme is matched
  case-insensitively.
- Load `API_KEYS` from the environment as a comma-separated list. Trim
  whitespace and ignore empty entries. Require at least one key.
- Outside `ENV=test`, require every key to be at least 32 characters. `ENV=test`
  may use short keys for fixtures.
- Keep only SHA-256 digests of the configured keys in memory. Hash the presented
  key and compare the fixed-length digest against every configured digest using
  `secrets.compare_digest`.
- Loop over all keys without an early return. The number of configured keys may
  be observable in timing, but which key matched must not be.
- Missing, malformed, or invalid credentials return `401 Unauthorized` with
  `WWW-Authenticate: Bearer` and a generic body. Do not distinguish missing
  from invalid, and do not echo the key.
- `/health` is public. `/health/db` and `/protected/ping` are protected.
  `/docs` and `/openapi.json` remain public for the portfolio demo.
- Do not log headers, keys, or query-string credentials. The request logger
  records request ID, method, path, status, and duration only.
- No key labels, per-key rate limits, or Redis in this PR. Phase 5 may add
  per-key limits.

The future `/ask` endpoint will use the same dependency. PR #9's data-shape
decision will be ADR 0006; this ADR is specifically API authentication.

## Consequences

- A single shared key has no identity, per-user revocation, or audit attribution.
  Rotating the key affects every client.
- There is no rate limiting or abuse throttling in this PR. Phase 5 (Redis) is
  the intended next step.
- The number of configured keys may leak through request timing because the
  loop runs over all keys; the identity of the matching key should not. This
  was not measured with a timing test in this PR.
- Keys must only travel over HTTPS in production. The local HTTP test is not a
  production transport guarantee.
- A public `/docs` exposes the API schema and the Bearer scheme. This was
  accepted for the portfolio demo; if the demo is private, disable docs in
  deployment.
- The app fails fast when `ENV` or `API_KEYS` is missing/blank, and rejects
  short keys outside `ENV=test`.
- `test_readonly.py` remains unmarked and uses `DATABASE_URL_READONLY`; the
  README/CI note explains that CI uses the Postgres 17 service while local
  runs may use live Supabase. This ADR does not change database access.

UNVERIFIED: production HTTPS termination, reverse-proxy header handling, and
the actual timing leakage of key count were not measured here.

## Alternatives considered

- `X-API-Key` header: simpler for some clients, but less standard for OpenAPI
  and Swagger UI; rejected in favor of Bearer.
- JWT/OAuth: better identity and scopes, but much heavier for a single-agent
  portfolio demo and outside Phase 2.
- Per-user keys/database: supports revocation/identity, but requires user
  management and is Phase 5+.
- Supabase Auth: could delegate identity, but the agent is a server-side client
  and this would change the deployment/auth model.
- No auth: unacceptable for data endpoints; `/health/db` can open DB
  connections and `/protected/ping` is the dependency test.