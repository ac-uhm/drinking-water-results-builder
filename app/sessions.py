"""The sign-in cookie: who is signed in, signed with SESSION_SECRET so it can't be forged (D-130).

Python's standard library only, as for the password hashes (D-119): the cookie holds a little JSON and an HMAC of
it. It names the user and, for the practice reviewer, their practice copy; it holds nothing secret. It ends after
EIGHT_HOURS, or when the person signs out.
"""

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass

COOKIE = "session"
EIGHT_HOURS = 8 * 60 * 60


@dataclass(frozen=True)
class Session:
    user_id: int
    practice_run_id: int | None = None  # the practice reviewer's own practice copy (D-075)


def _signature(secret: str, body: str) -> str:
    digest = hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def sign(session: Session, secret: str, now: float | None = None) -> str:
    """The cookie's value for a session that starts now."""
    payload = {"u": session.user_id, "p": session.practice_run_id, "exp": int((now or time.time()) + EIGHT_HOURS)}
    body = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode().rstrip("=")
    return f"{body}.{_signature(secret, body)}"


def read(value: str | None, secret: str, now: float | None = None) -> Session | None:
    """The session in a cookie, or None when there is no cookie, it was changed, or it has ended."""
    if not value or "." not in value or not secret:
        return None
    body, signature = value.rsplit(".", 1)
    if not hmac.compare_digest(signature, _signature(secret, body)):
        return None
    try:
        payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        user_id, practice, expires = int(payload["u"]), payload.get("p"), int(payload["exp"])
    except (ValueError, KeyError, TypeError):
        return None
    if expires < (now or time.time()):
        return None
    return Session(user_id, None if practice is None else int(practice))
