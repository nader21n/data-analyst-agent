import os
from pathlib import Path

from dotenv import load_dotenv

# Tests need a valid config even when a developer's local .env has a short
# placeholder key. These are test-only dummy keys, never real credentials.
os.environ["ENV"] = "test"
os.environ["API_KEYS"] = "test-key-1"

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
