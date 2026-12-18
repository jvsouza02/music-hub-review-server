from datetime import UTC, datetime, timedelta

import jwt
import pytest
from hypothesis import given
from hypothesis import settings as hypothesis_settings
from hypothesis import strategies as st

from src.core.config import settings
from src.core.security import (
    create_access_token,
    decode_token,
    generate_password_hash,
    refresh_access_token,
    verify_password,
)


def test_password_hash_verifies_original_password():
    password = "Correct Horse Battery Staple"

    password_hash = generate_password_hash(password)

    assert password_hash != password
    assert verify_password(password, password_hash)


def test_password_hash_rejects_different_password():
    password_hash = generate_password_hash("correct-password")

    assert not verify_password("incorrect-password", password_hash)


def test_access_token_contains_subject_and_access_type():
    token = create_access_token({"sub": "user-123"})

    payload = decode_token(token)

    assert payload["sub"] == "user-123"
    assert payload["type"] == "access"
    assert "exp" in payload


def test_refresh_token_contains_subject_and_refresh_type():
    token = refresh_access_token(
        {
            "sub": "user-123",
            "jti": "token-123",
            "family": "family-123",
        }
    )

    payload = decode_token(token)

    assert payload["sub"] == "user-123"
    assert payload["jti"] == "token-123"
    assert payload["family"] == "family-123"
    assert payload["type"] == "refresh"
    assert "exp" in payload


def test_decode_token_rejects_malformed_token():
    with pytest.raises(jwt.PyJWTError):
        decode_token("not-a-valid-jwt")


def test_decode_token_rejects_expired_token():
    expired_token = jwt.encode(
        {
            "sub": "user-123",
            "exp": datetime.now(UTC) - timedelta(seconds=10),
        },
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )

    with pytest.raises(jwt.ExpiredSignatureError):
        decode_token(expired_token)


@hypothesis_settings(max_examples=40, deadline=None)
@given(
    subject=st.text(
        alphabet=st.characters(blacklist_categories=("Cs",)),
        min_size=1,
        max_size=80,
    )
)
def test_access_token_round_trips_arbitrary_string_subjects(subject: str):
    token = create_access_token({"sub": subject})

    payload = decode_token(token)

    assert payload["sub"] == subject
    assert payload["type"] == "access"
