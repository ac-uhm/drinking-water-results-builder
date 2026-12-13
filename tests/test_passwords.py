"""Password hashes (D-119): scrypt from the standard library, with the settings and salt kept in the hash."""

from app.passwords import hash_password, verify_password


def test_a_password_matches_its_own_hash_and_nothing_else() -> None:
    stored = hash_password("correct horse battery")
    assert verify_password("correct horse battery", stored)
    assert not verify_password("correct horse batterz", stored)


def test_the_hash_names_its_settings_and_never_holds_the_password() -> None:
    stored = hash_password("correct horse battery")
    assert stored.startswith("scrypt$16384$8$1$")
    assert "correct" not in stored


def test_two_hashes_of_one_password_differ_because_each_has_its_own_salt() -> None:
    assert hash_password("same password") != hash_password("same password")
    assert hash_password("same password", salt=b"0" * 16) == hash_password("same password", salt=b"0" * 16)


def test_no_hash_or_an_unreadable_one_never_matches() -> None:
    assert not verify_password("anything", None)  # the practice reviewer
    assert not verify_password("anything", "")
    assert not verify_password("anything", "not a hash")
    assert not verify_password("anything", "bcrypt$1$2$3$4$5")
    assert not verify_password("anything", "scrypt$x$8$1$AAAA$AAAA")
