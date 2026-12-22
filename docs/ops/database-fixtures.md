# Database fixture safety

## What happened
`tests/test_pr9_data_shape.py` (commit `515615c`, PR #9) had an autouse fixture that inserted `TS1/TS2/TS3`, `TST.*`, observations, coverage and aliases into `DATABASE_URL_ADMIN`. It had no cleanup. If that test was run against Supabase, the fixture landed in the real database.

## Cleanup
Deleted only exact keys:
- `TS1/TS2/TS3` countries
- `TST.GDP/TST.IDX/TST.POP` indicators
- related observations, coverage rows, and `TS1` aliases
- refreshed `v_country_year`
- added `('مصر','EGY','ar',true)` so Arabic Egypt resolution still works.

Verified counts after cleanup: countries=265, observations=969272, indicators=122, aliases=456, v_country_year=9540, zero fixture rows. TSA/TSS remain as legitimate aggregates.

## Prevention
- Fixture/write tests use `TEST_DATABASE_URL_ADMIN`, never production `DATABASE_URL_ADMIN`.
- `validate_test_admin_url()` refuses non-local hosts; allowed: localhost/127.0.0.1/::1 and the CI service host `postgres`.
- `tests/test_pr9_data_shape.py` is marked `supabase`.
- `tests/test_no_fixture_rows.py` is marked `supabase` and asserts zero fixture rows on the real read-only database.
- The non-supabase suite runs with no `DATABASE_URL_ADMIN`/`TEST_DATABASE_URL_ADMIN`.
- Never point fixture loaders at Supabase; use a disposable local/CI database.

## Notes
- Do not add `DATABASE_URL_ADMIN` or `TEST_DATABASE_URL_ADMIN` to Render.
- The app uses `DATABASE_URL_READONLY` as `agent_readonly`; `SET ROLE` from the SQL Editor is not required for the app.
