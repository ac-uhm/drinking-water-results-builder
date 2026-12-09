"""Let the app's database role log in: give it a new random password and save its connection string.

The role, results_app, and what it may do come from a migration. This script sets a
random password on it, checks that it can log in, and writes its connection string to
the env file as APP_DATABASE_URL. Neither the password nor the string is printed.

Run it again to change the password, then update the DATABASE_URL secret on Cloud Run.

Run: uv run python scripts/set_app_role_password.py [--env-file PATH]
"""

import argparse
import os
import secrets
import sys
from urllib.parse import quote, urlsplit, urlunsplit

import psycopg
from dotenv import load_dotenv, set_key
from psycopg import sql

ROLE = "results_app"


def role_url(owner_url: str, password: str) -> str:
    """The owner's connection string with the role and its password in place of the owner's."""
    parts = urlsplit(owner_url)
    host = parts.hostname or ""
    if parts.port:
        host = f"{host}:{parts.port}"
    return urlunsplit(parts._replace(netloc=f"{ROLE}:{quote(password, safe='')}@{host}"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--env-file", default=".env", help="where to write APP_DATABASE_URL (default: .env)")
    args = parser.parse_args()

    load_dotenv()
    owner_url = os.getenv("DATABASE_URL")
    if not owner_url:
        sys.exit("DATABASE_URL is not set. It must be the owner's connection string.")

    password = secrets.token_urlsafe(32)  # 256 random bits; Neon asks for at least 60
    with psycopg.connect(owner_url) as conn:
        conn.execute(sql.SQL("ALTER ROLE {} WITH LOGIN PASSWORD {}").format(
            sql.Identifier(ROLE), sql.Literal(password)))

    app_url = role_url(owner_url, password)
    with psycopg.connect(app_url) as conn:
        row = conn.execute("SELECT current_user").fetchone()
    if row is None or row[0] != ROLE:
        sys.exit(f"Logged in, but not as {ROLE}. APP_DATABASE_URL was not saved.")

    set_key(args.env_file, "APP_DATABASE_URL", app_url, quote_mode="never")
    print(f"{ROLE} can log in. APP_DATABASE_URL saved to {args.env_file}; nothing secret was printed.")


if __name__ == "__main__":
    main()
