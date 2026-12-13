"""Password hashes with Python's built-in hashlib.scrypt (D-119): no new dependency.

A stored hash holds its own settings and salt, "scrypt$N$r$p$salt$hash" with the salt and hash in base64, so the
settings can change later without breaking the hashes already saved.
"""

import base64
import hashlib
import hmac
import secrets

N, R, P = 2**14, 8, 1  # scrypt's cost settings: about 16 MB of memory and 50 ms per check
SALT_BYTES = 16
KEY_BYTES = 32


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    # maxmem leaves room above scrypt's own 128 * n * r bytes; the default 32 MB is too tight for larger n.
    return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, dklen=KEY_BYTES, maxmem=128 * n * r * 2 + 1024 * 1024)


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt if salt is not None else secrets.token_bytes(SALT_BYTES)
    key = _scrypt(password, salt, N, R, P)
    return "$".join(["scrypt", str(N), str(R), str(P), base64.b64encode(salt).decode(), base64.b64encode(key).decode()])


def verify_password(password: str, stored: str | None) -> bool:
    """True if the password matches the stored hash. An account with no hash (the practice reviewer) never
    matches, and neither does a hash this module can't read."""
    if not stored:
        return False
    try:
        scheme, n, r, p, salt, key = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(key)
        actual = _scrypt(password, base64.b64decode(salt), int(n), int(r), int(p))
    except ValueError:
        return False
    return hmac.compare_digest(actual, expected)
