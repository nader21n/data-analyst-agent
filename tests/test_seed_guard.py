import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_seed_loader_refuses_production():
    env = os.environ.copy()
    env["ENV"] = "production"
    env["DATABASE_URL_ADMIN"] = "postgresql://postgres:***@localhost:5432/data_analyst_agent"

    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "load_seed.py")],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert "Refusing to load the synthetic seed" in result.stderr
