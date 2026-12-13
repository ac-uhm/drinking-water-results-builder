"""The sign-in cookie (app/sessions.py): signed, so it can't be changed, and it ends after eight hours."""

from app.sessions import EIGHT_HOURS, Session, read, sign


def test_a_signed_session_reads_back_with_its_practice_copy() -> None:
    value = sign(Session(7, 42), "secret", now=1000)
    assert read(value, "secret", now=1001) == Session(7, 42)
    assert read(sign(Session(7), "secret", now=1000), "secret", now=1001) == Session(7, None)


def test_a_changed_cookie_another_secret_or_no_secret_is_refused() -> None:
    value = sign(Session(7), "secret", now=1000)
    signature = value.rsplit(".", 1)[1]
    forged = sign(Session(1), "secret", now=1000).rsplit(".", 1)[0] + "." + signature
    assert read(forged, "secret", now=1001) is None
    assert read(value, "another secret", now=1001) is None
    assert read(value, "", now=1001) is None
    assert read("not a cookie", "secret") is None
    assert read(None, "secret") is None


def test_a_session_ends_after_eight_hours() -> None:
    value = sign(Session(7), "secret", now=1000)
    assert read(value, "secret", now=1000 + EIGHT_HOURS - 1) is not None
    assert read(value, "secret", now=1000 + EIGHT_HOURS + 1) is None
