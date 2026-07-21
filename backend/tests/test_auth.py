from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.core.security import (
    AuthenticationError,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def _settings() -> Settings:
    return Settings(
        _env_file=None,
        jwt_secret=SecretStr("test-secret-that-is-not-used-outside-tests"),
        jwt_access_token_expire_minutes=60,
    )


def test_argon2_password_hash_never_stores_plaintext() -> None:
    password = "Strong-Test-Password-2026!"
    encoded = hash_password(password)

    assert encoded != password
    assert encoded.startswith("$argon2")
    assert verify_password(password, encoded) is True
    assert verify_password("wrong-password", encoded) is False


def test_jwt_round_trip_contains_user_subject() -> None:
    user_id = uuid4()
    token, expires_in = create_access_token(user_id, _settings())

    assert expires_in == 3600
    assert decode_access_token(token, _settings()) == user_id


def test_expired_or_tampered_jwt_is_rejected() -> None:
    user_id = uuid4()
    token, _ = create_access_token(
        user_id,
        _settings(),
        now=datetime(2020, 1, 1, tzinfo=UTC),
    )

    with pytest.raises(AuthenticationError):
        decode_access_token(token, _settings())
    with pytest.raises(AuthenticationError):
        decode_access_token(f"{token}tampered", _settings())
