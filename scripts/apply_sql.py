"""Apply a .sql file with the admin connection."""

import os
import sys
from pathlib import Path

import psycopg
import psycopg.sql
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

if len(sys.argv) != 2:
    raise SystemExit("Usage: python scripts/apply_sql.py <path/to/file.sql>")

sql_path = Path(sys.argv[1])
if not sql_path.is_absolute():
    sql_path = ROOT / sql_path
if not sql_path.exists():
    raise SystemExit(f"SQL file not found: {sql_path}")

admin_url = os.getenv("DATABASE_URL_ADMIN")
if not admin_url:
    raise SystemExit("DATABASE_URL_ADMIN is not set.")

with psycopg.connect(admin_url) as conn:
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute(psycopg.sql.SQL(sql_path.read_text(encoding="utf-8")))

print(f"applied {sql_path}")
