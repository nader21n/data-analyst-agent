"""Load the tiny synthetic CI seed only when ENV is local or test."""

import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

env = (os.getenv("ENV") or "").strip().lower()
if env not in {"local", "test"}:
    raise SystemExit(
        f"Refusing to load the synthetic seed: ENV={env!r}. Set ENV=local or ENV=test explicitly."
    )

admin_url = os.getenv("DATABASE_URL_ADMIN")
if not admin_url:
    raise SystemExit("DATABASE_URL_ADMIN is not set.")

seed_path = ROOT / "db" / "fixtures" / "ci_seed.sql"
if not seed_path.exists():
    raise SystemExit(f"Seed file not found: {seed_path}")

sql = seed_path.read_text(encoding="utf-8")

with psycopg.connect(admin_url) as conn:
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute(sql)
        cur.execute("SELECT count(*) FROM countries")
        countries = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM indicators")
        indicators = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM observations")
        observations = cur.fetchone()[0]

print(f"seed loaded: countries={countries} indicators={indicators} observations={observations}")
