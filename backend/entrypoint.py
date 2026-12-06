import os
import subprocess
import sys
import time

from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError


def main() -> None:
    database_url = os.environ["DATABASE_URL"]
    engine = create_engine(database_url, pool_pre_ping=True)
    deadline = time.monotonic() + 120

    while True:
        try:
            with engine.connect():
                break
        except OperationalError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(2)
    engine.dispose()

    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        check=True,
    )
    os.execv(
        sys.executable,
        [
            sys.executable,
            "-m",
            "uvicorn",
            "backend.main:app",
            "--host",
            "0.0.0.0",
            "--port",
            "8000",
        ],
    )


if __name__ == "__main__":
    main()

