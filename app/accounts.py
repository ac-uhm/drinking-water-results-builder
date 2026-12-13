"""Create or update the app's accounts: the maintainer, the reviewers and the practice reviewer (D-119, D-120, D-127).

People sign in by their initials, such as apc, so no one's name is written here or shown on screen (D-127). Each
username, role and password is typed at the prompt, never taken from an argument, an environment variable or a
file, and only the password's scrypt hash is stored. The practice reviewer has no password. Run it again to change
a password: an account with the same username is updated, not added.

Run: uv run python -m app.accounts      (against DATABASE_URL, the owner's connection string)
"""

import getpass
import os
import re
import sys
from collections.abc import Callable

import psycopg
from dotenv import load_dotenv

from app.passwords import hash_password

USERNAME = re.compile(r"[a-z]{2,6}")  # initials, such as apc
ROLES = ("maintainer", "reviewer")
PRACTICE = "Practice reviewer"  # not a person: the account behind "Try reviewing as a practice reviewer"

Ask = Callable[[str], str]


def ask_twice(username: str, ask_secret: Ask) -> str:
    """A password typed twice until both match and it is long enough."""
    while True:
        first = ask_secret(f"Password for {username} (at least 12 characters): ")
        if len(first) < 12:
            print("Too short.")
        elif first != ask_secret("Type it again: "):
            print("They don't match.")
        else:
            return first


def ask_account(ask: Ask) -> tuple[str, str] | None:
    """One username and role, or None when the username is left blank."""
    while True:
        username = ask("Username, as lower-case initials (blank to finish): ").strip().lower()
        if not username:
            return None
        if USERNAME.fullmatch(username):
            break
        print("Use 2 to 6 letters, such as apc.")
    while True:
        role = ask("Role (maintainer or reviewer): ").strip().lower()
        if role in ROLES:
            return username, role
        print("Type maintainer or reviewer.")


def create_accounts(conn: psycopg.Connection, ask: Ask, ask_secret: Ask) -> list[str]:
    """Save the accounts typed at the prompt and the practice reviewer, and return their usernames. Nothing secret is
    returned or printed."""
    saved = []
    with conn.transaction():
        while (account := ask_account(ask)) is not None:
            username, role = account
            conn.execute(
                "INSERT INTO users (name, role, password_hash) VALUES (%s, %s, %s) "
                "ON CONFLICT (name) DO UPDATE SET role = EXCLUDED.role, password_hash = EXCLUDED.password_hash",
                (username, role, hash_password(ask_twice(username, ask_secret))))
            saved.append(username)
        conn.execute(
            "INSERT INTO users (name, role, password_hash) VALUES (%s, 'practice', NULL) "
            "ON CONFLICT (name) DO UPDATE SET role = EXCLUDED.role, password_hash = NULL", (PRACTICE,))
    return [*saved, PRACTICE]


def main() -> None:
    load_dotenv()
    url = os.getenv("DATABASE_URL")
    if not url:
        sys.exit("DATABASE_URL is not set. It must be the owner's connection string.")
    with psycopg.connect(url) as conn:
        names = create_accounts(conn, input, getpass.getpass)
    print(f"Saved accounts: {', '.join(names)}. Nothing secret was printed or written to a file.")


if __name__ == "__main__":
    main()
