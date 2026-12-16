"""Create (or reset) the read-only database login the AI's SQL runs with, and save it in .env.

Run once per database, after `alembic upgrade head`:  uv run python -m scripts.create_analyst
It uses DATABASE_URL, gives the login a new random password and writes ANALYST_DATABASE_URL to
.env without printing it. The login can read the views in the `analysis` schema and nothing else.
"""

import re
import secrets
from pathlib import Path

import psycopg
from psycopg import sql
from sqlalchemy.engine import make_url

from app.core.config import get_settings

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


def create_analyst(admin_url: str, role: str = "analyst") -> str:
    """Create the login (or give it a new password), let it read only `analysis`, return its URL."""
    url = make_url(admin_url)
    password = secrets.token_urlsafe(32)
    name = sql.Identifier(role)
    plain_url = url.set(drivername="postgresql").render_as_string(hide_password=False)
    with psycopg.connect(plain_url) as conn:
        exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone()
        verb = sql.SQL("ALTER" if exists else "CREATE")
        conn.execute(
            sql.SQL("{} ROLE {} LOGIN PASSWORD {}").format(verb, name, sql.Literal(password))
        )
        conn.execute(sql.SQL("GRANT USAGE ON SCHEMA analysis TO {}").format(name))
        conn.execute(sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA analysis TO {}").format(name))
        # Views added by later migrations too.
        conn.execute(
            sql.SQL(
                "ALTER DEFAULT PRIVILEGES IN SCHEMA analysis GRANT SELECT ON TABLES TO {}"
            ).format(name)
        )
    return url.set(username=role, password=password).render_as_string(hide_password=False)


def save_to_env(url: str, env_file: Path = ENV_FILE) -> None:
    """Set ANALYST_DATABASE_URL in the .env file, replacing any earlier value."""
    text = re.sub(r"(?m)^ANALYST_DATABASE_URL=.*\n?", "", env_file.read_text())
    env_file.write_text(f"{text.rstrip()}\nANALYST_DATABASE_URL={url}\n")


if __name__ == "__main__":
    save_to_env(create_analyst(get_settings().database_url.get_secret_value()))
    print("Created the analyst login and saved ANALYST_DATABASE_URL in .env.")
