"""Load .env without printing values, then run a command."""

import subprocess
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

if len(sys.argv) < 2:
    raise SystemExit("Usage: python scripts/run_with_env.py <command> [args...]")

print("Loaded .env (values not printed).")
raise SystemExit(subprocess.run(sys.argv[1:]).returncode)
