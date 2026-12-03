"""Real asymmetric signatures and mocked JWKS; never uses the network."""

import base64
import hashlib
import hmac
import json
from datetime import datetime, timezone
from unittest.mock import Mock

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.core.auth import get_current_user, get_jwks_client, require_role

ISSUER = "https://fictional.supabase.co/auth/v1"


@pytest.fixture
def auth(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SUPABASE_URL", ISSUER.removesuffix("/auth/v1"))
    private = ec.generate_private_key(ec.SECP256R1())
    public = jwt.PyJWK.from_dict(json.loads(jwt.algorithms.ECAlgorithm.to_jwk(private.public_key())))
    jwks = Mock()
    jwks.get_signing_key_from_jwt.return_value = public
    monkeypatch.setattr("app.core.auth.get_jwks_client", Mock(return_value=jwks))
    app = FastAPI()
    app.get("/principal")(lambda user=Depends(get_current_user): user)
    app.get("/restricted")(lambda user=Depends(require_role("officer")): user)
    claims = {
        "sub": "00000000-0000-0000-0000-000000000002", "email": "traveller@example.com",
        "aud": "authenticated", "iss": ISSUER,
        "exp": int(datetime.now(timezone.utc).timestamp()) + 3600,
        "app_metadata": {"role": "traveller", "nic_verified": True},
        "user_metadata": {"role": "admin"},
    }
    def headers(**changes):
        return {"Authorization": "Bearer " + jwt.encode({**claims, **changes}, private, algorithm="ES256", headers={"kid": "fictional"})}
    with TestClient(app) as api:
        yield api, headers, jwks


def test_valid_token(auth):
    api, headers, jwks = auth
    response = api.get("/principal", headers=headers())
    assert response.status_code == 200
    assert response.json()["role"] == "traveller"
    assert response.json()["nic_verified"] is True
    jwks.get_signing_key_from_jwt.assert_called_once()


@pytest.mark.parametrize("changes", [
    {"exp": 1}, {"aud": "other"}, {"iss": "https://wrong.example.com"},
    {"app_metadata": {}}, {"app_metadata": None}, {"sub": "invalid"},
])
def test_invalid_claims(auth, changes):
    api, headers, _ = auth
    response = api.get("/principal", headers=headers(**changes))
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_missing_and_wrong_role(auth):
    api, headers, _ = auth
    assert api.get("/principal").status_code == 401
    assert api.get("/restricted", headers=headers()).status_code == 403
    assert api.get("/restricted", headers=headers(app_metadata={"role": "officer"})).status_code == 200


@pytest.mark.parametrize("environment", ["production", "staging", "DEV", "test"])
def test_dev_stub_rejected(auth, monkeypatch, environment):
    api, _, _ = auth
    monkeypatch.setenv("APP_ENV", environment)
    assert api.get("/principal", headers={"X-Dev-Role": "admin"}).status_code == 401


def test_dev_stub_and_no_fallback(auth, monkeypatch):
    api, _, _ = auth
    monkeypatch.setenv("APP_ENV", "dev")
    assert api.get("/principal", headers={"X-Dev-Role": "traveller"}).status_code == 200
    for authorization in ("Basic abc", "Bearer invalid"):
        assert api.get("/principal", headers={"Authorization": authorization, "X-Dev-Role": "admin"}).status_code == 401


def test_invalid_signature_and_legacy(auth):
    api, _, _ = auth
    other = ec.generate_private_key(ec.SECP256R1())
    token = jwt.encode({"exp": 9999999999}, other, algorithm="ES256")
    assert api.get("/principal", headers={"Authorization": "Bearer " + token}).status_code == 401
    token = jwt.encode({"exp": 9999999999}, "fictional-signing-value-for-tests-only", algorithm="HS256")
    assert api.get("/principal", headers={"Authorization": "Bearer " + token}).status_code == 401
    token = jwt.encode({"exp": 9999999999}, None, algorithm="none")
    assert api.get("/principal", headers={"Authorization": "Bearer " + token}).status_code == 401


def test_hmac_token_signed_with_the_public_key_is_rejected(auth):
    """Algorithm confusion: an HS256 token keyed with the JWKS public key must fail."""
    api, _, jwks = auth
    public_pem = jwks.get_signing_key_from_jwt.return_value.key.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    )

    def segment(value: dict) -> bytes:
        return base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b"=")

    claims = {
        "sub": "00000000-0000-0000-0000-000000000002", "email": "traveller@example.com",
        "aud": "authenticated", "iss": ISSUER, "exp": 9999999999,
        "app_metadata": {"role": "admin"},
    }
    signing_input = segment({"alg": "HS256", "typ": "JWT", "kid": "fictional"}) + b"." + segment(claims)
    signature = base64.urlsafe_b64encode(hmac.new(public_pem, signing_input, hashlib.sha256).digest()).rstrip(b"=")
    forged = (signing_input + b"." + signature).decode()
    assert api.get("/principal", headers={"Authorization": "Bearer " + forged}).status_code == 401


def test_jwks_factory_cache():
    get_jwks_client.cache_clear()
    first = get_jwks_client(ISSUER + "/.well-known/jwks.json")
    assert get_jwks_client(ISSUER + "/.well-known/jwks.json") is first
    assert first.jwk_set_cache.lifespan == 300
