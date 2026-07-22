"""Wait for the configured MySQL database to accept connections."""

from __future__ import annotations

import sys
import time

from sqlalchemy import text

from coding_agent.config import load_config, redact_url_password
from coding_agent.database.engine import get_engine


def main() -> int:
    config = load_config()
    deadline = time.time() + 60
    last_error = "database did not respond"

    while time.time() < deadline:
        try:
            engine = get_engine(config)
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            return 0
        except Exception as exc:
            last_error = type(exc).__name__
            time.sleep(2)

    safe_url = redact_url_password(config.database_url)
    print(f"MySQL did not become ready for {safe_url}: {last_error}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
