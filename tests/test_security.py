"""Unit tests for password hashing and JWT helpers in app/auth.py."""
from datetime import timedelta

from jose import jwt

from app.auth import (
    create_access_token,
    decode_access_token,
    get_password_hash,
    verify_password,
)
from app.core.config import settings


class TestPasswordHashing:
    def test_correct_password_verifies(self):
        hashed = get_password_hash("@123Check")
        assert verify_password("@123Check", hashed)

    def test_wrong_password_is_rejected(self):
        hashed = get_password_hash("@123Check")
        assert not verify_password("@123check", hashed)

    def test_hash_is_not_the_plain_password(self):
        assert "@123Check" not in get_password_hash("@123Check")

    def test_same_password_gives_different_hashes(self):
        # A random salt per hash, so equal passwords do not look equal in the DB.
        assert get_password_hash("same") != get_password_hash("same")

    def test_hash_format(self):
        scheme, iterations, salt, digest = get_password_hash("x", iterations=1000).split("$")
        assert scheme == "pbkdf2"
        assert iterations == "1000"
        assert salt and digest

    def test_placeholder_hashes_from_seed_data_never_verify(self):
        # The seeded demo users have hashes like this, so nobody can log in as them.
        assert not verify_password("password", "password-hash-alice")

    def test_malformed_hashes_return_false_instead_of_crashing(self):
        for bad in ["", "pbkdf2$", "pbkdf2$abc$zz$zz", "bcrypt$1$aa$bb"]:
            assert verify_password("anything", bad) is False


class TestAccessTokens:
    def test_round_trip_keeps_claims(self):
        token = create_access_token({"sub": "1002", "role": "User"})
        payload = decode_access_token(token)
        assert payload["sub"] == "1002"
        assert payload["role"] == "User"
        assert "exp" in payload

    def test_token_signed_with_other_key_is_rejected(self):
        forged = jwt.encode({"sub": "1"}, "some-other-key", algorithm=settings.ALGORITHM)
        assert decode_access_token(forged) == {}

    def test_expired_token_is_rejected(self):
        token = create_access_token({"sub": "1"}, expires_delta=timedelta(minutes=-1))
        assert decode_access_token(token) == {}

    def test_garbage_is_rejected(self):
        assert decode_access_token("not-a-token") == {}
