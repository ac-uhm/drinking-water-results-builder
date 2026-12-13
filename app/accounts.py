"""Create or update the app's accounts: the maintainer, the reviewers and the practice reviewer (D-119, D-120, D-125).

Each password is typed at the prompt, never taken from an argument, an environment variable or a file, and only its
scrypt hash is stored. The practice reviewer has no password. Run it again to change a password.

Run: uv run python -m app.accounts      (against DATABASE_URL, the owner's connection string)
"""

import getpass
import os
import sys
from collections.abc import Callable

import psycopg
from dotenv import load_dotenv

from app.passwords import hash_password

ACCOUNTS = [("A. Ceria", "maintainer"), ("E. Clarke", "reviewer"), ("A. Kagawa-Viviani", "reviewer")]
PRACTICE = ("Practice reviewer", "practice")


def ask_twice(name: str, ask: Callable[[str], str]) -> str:
    """A password typed twice until both match and it is long enough."""
    while True:
        first = ask(f"Password for {name} (at least 12 characters): ")
        if len(first) < 12:
            print("Too short.")
        elif first != ask("Type it again: "):
            print("They don't match.")
        else:
            return first


def create_accounts(conn: psycopg.Connection, ask: Callable[[str], str]) -> list[str]:
    """Save the three accounts and return their names. Nothing secret is returned or printed."""
    with conn.transaction():
        for name, role in ACCOUNTS:
            conn.execute(
                "INSERT INTO users (name, role, password_hash) VALUES (%s, %s, %s) "
                "ON CONFLICT (name) DO UPDATE SET role = EXCLUDED.role, password_hash = EXCLUDED.password_hash",
                (name, role, hash_password(ask_twice(name, ask))))
        name, role = PRACTICE
        conn.execute(
            "INSERT INTO users (name, role, password_hash) VALUES (%s, %s, NULL) "
            "ON CONFLICT (name) DO UPDATE SET role = EXCLUDED.role, password_hash = NULL", (name, role))
    return [name for name, _ in [*ACCOUNTS, PRACTICE]]


def main() -> None:
    load_dotenv()
    url = os.getenv("DATABASE_URL")
    if not url:
        sys.exit("DATABASE_URL is not set. It must be the owner's connection string.")
    with psycopg.connect(url) as conn:
        names = create_accounts(conn, getpass.getpass)
    print(f"Saved accounts: {', '.join(names)}. Nothing secret was printed or written to a file.")


if __name__ == "__main__":
    main()
