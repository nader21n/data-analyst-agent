# Supabase reload plan (sparse 1990+)

## Constraint

- Supabase storage limit is treated as a **hard 500 MB**.
- Current Supabase DB is about **359 MB** (measured earlier).
- Available headroom is about **141 MB** before reload.
- Local sparse DB is about **172 MB**, but Supabase has its own objects/indexes/WAL; measure, do not assume.

## Why not keep old and new

`TRUNCATE` inside a transaction keeps old files until commit. That can make the peak larger. The reload must `TRUNCATE` outside a transaction, then load new data.

## Order of operations

1. **Pre-check**
   - `pg_database_size`, `pg_total_relation_size('observations')`, `pg_table_size`, `pg_indexes_size`.
   - `pg_ls_waldir()` total size.
   - `pg_replication_slots` and retained WAL.
   - `SHOW max_wal_size`.
2. **Backup/rebuild path**
   - Prefer `pg_dump` if available.
   - Otherwise the raw WDI zip + manifest sha256 is the rebuild path.
3. **Drop old indexes** (keep PK and composite):
   - `observations_country_iso3_idx`
   - `observations_value_idx`
   - `observations_indicator_code_idx`
   - `observations_year_idx`
4. **`TRUNCATE` outside a transaction**
   - `TRUNCATE observations, indicators, countries RESTART IDENTITY CASCADE;`
   - `CASCADE` can wipe `country_aliases`; reload aliases after.
5. **Load**
   - `python build_long_format.py`
   - `python load_wdi.py`
   - `python scripts/load_country_aliases.py`
6. **Recompute**
   - `psql -f db/coverage.sql`
   - `python scripts/build_views.py`
   - `psql -f db/views.sql` (or refresh matview concurrently)
   - `ANALYZE observations`
7. **Recreate indexes** if dropped:
   - composite `(indicator_code, year) INCLUDE (country_iso3, value)`
   - PK remains.
8. **Post-check**
   - observations: 969,272 / 0 NULL / 1990–2025 / 0 pre-1990.
   - coverage: 29,743.
   - aliases: 456; short_name: 265.
   - flags: MENA 23, Arab League 22, GCC 6.
   - matview: 9,540 rows, populated.
   - size/WAL/slots after.
   - `/health/db` with key → 200.

## Stop condition

If after reload the DB is close to or above 500 MB, stop. Do not keep adding objects. Restore/rebuild from backup or raw data if possible.