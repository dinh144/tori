import base64
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from time import sleep
from typing import Any
from urllib.parse import parse_qs, urlsplit

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from tori.auth import login_provider
from tori.login_providers import (
    FacebookLogin,
    GoogleKeys,
    GoogleLogin,
    ProviderError,
    VerifiedIdentity,
    google_jwks,
)
from tori.main import app

origin = "https://tori.test"
google_callback = f"{origin}/api/auth/google/callback"


@pytest.fixture(scope="module")
def keys() -> tuple[rsa.RSAPrivateKey, rsa.RSAPrivateKey]:
    return (
        rsa.generate_private_key(public_exponent=65537, key_size=2048),
        rsa.generate_private_key(public_exponent=65537, key_size=2048),
    )


@pytest.mark.parametrize(
    "case",
    [
        "valid",
        "workspace",
        "third_party",
        "empty_hd",
        "gmail_suffix",
        "bad_signature",
        "bad_audience",
        "bad_issuer",
        "expired",
        "unverified",
    ],
)
def test_google_validates_identity_and_uses_pkce(
    monkeypatch: pytest.MonkeyPatch,
    keys: tuple[rsa.RSAPrivateKey, rsa.RSAPrivateKey],
    case: str,
) -> None:
    signer, other_signer = keys
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(signer.public_key()))
    jwk["kid"] = "test-key"
    claims = {
        "sub": "google-subject",
        "iss": "https://accounts.google.com"
        if case != "bad_issuer"
        else "https://other.test",
        "aud": "client-id" if case != "bad_audience" else "different-app",
        "exp": datetime.now(UTC) + timedelta(minutes=-5 if case == "expired" else 5),
        "email": "buyer@gmail.com",
        "email_verified": case != "unverified",
    }
    if case in ("workspace", "third_party", "empty_hd"):
        claims["email"] = "buyer@example.test"
    if case == "workspace":
        claims["hd"] = "example.test"
    elif case == "empty_hd":
        claims["hd"] = " "
    elif case == "gmail_suffix":
        claims["email"] = "buyer@gmail.com.example.test"
    token = jwt.encode(
        claims,
        other_signer if case == "bad_signature" else signer,
        algorithm="RS256",
        headers={"kid": "test-key"},
    )
    verifier = "a" * 64
    key_fetches = 0

    def fake_provider(
        url: str,
        *,
        form: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[dict[str, Any], str]:
        nonlocal key_fetches
        if url == google_jwks:
            key_fetches += 1
            return {"keys": [jwk]}, "public, max-age=3600"
        assert url == "https://oauth2.googleapis.com/token"
        assert form == {
            "grant_type": "authorization_code",
            "code": "authorization-code",
            "code_verifier": verifier,
            "client_id": "client-id",
            "client_secret": "client-secret-placeholder",
            "redirect_uri": google_callback,
        }
        return {"id_token": token}, "no-store"

    monkeypatch.setattr("tori.login_providers.google_keys", GoogleKeys())
    monkeypatch.setattr("tori.login_providers.provider_response", fake_provider)
    provider = GoogleLogin("client-id", "client-secret-placeholder", google_callback)
    authorization = urlsplit(provider.authorization_url("browser-state", verifier))
    query = parse_qs(authorization.query)
    assert authorization.netloc == "accounts.google.com"
    assert query == {
        "client_id": ["client-id"],
        "redirect_uri": [google_callback],
        "response_type": ["code"],
        "scope": ["openid email"],
        "state": ["browser-state"],
        "code_challenge": [
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .decode()
            .rstrip("=")
        ],
        "code_challenge_method": ["S256"],
    }
    for _ in range(2):
        if case not in ("bad_signature", "bad_audience", "bad_issuer", "expired"):
            identity = provider.exchange("authorization-code", verifier)
            assert identity == VerifiedIdentity(
                "google-subject", str(claims["email"]), case in ("valid", "workspace")
            )
        else:
            with pytest.raises(ProviderError, match="^invalid_token$"):
                provider.exchange("authorization-code", verifier)
    assert key_fetches == 1


class KeyServer:
    """Stands in for the HTTPS connection to Google's certs endpoint."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.now = 1000.0
        self.fetches = 0
        self.delay = 0.0
        self.status = 200
        self.cache_control: str | None = "public, max-age=3600, must-revalidate"
        self.kids = ["first"]
        self.store = GoogleKeys()
        monkeypatch.setattr("tori.login_providers.monotonic", lambda: self.now)
        monkeypatch.setattr("http.client.HTTPSConnection", self.connect)

    def connect(self, host: str, timeout: int) -> "KeyServer":
        assert host == "www.googleapis.com"
        self.fetches += 1
        sleep(self.delay)
        return self

    def request(self, method: str, path: str, **_: object) -> None:
        assert (method, path) == ("GET", "/oauth2/v3/certs")

    def getresponse(self) -> "KeyServer":
        return self

    def getheader(self, name: str, default: str) -> str:
        assert name == "Cache-Control"
        return self.cache_control or default

    def read(self, _: int) -> bytes:
        return json.dumps(
            {"keys": [{"kid": kid, "kty": "RSA"} for kid in self.kids]}
        ).encode()

    def close(self) -> None:
        pass

    def knows(self, kid: str) -> bool:
        return self.store.find(kid) is not None


def test_google_keys_are_kept_for_max_age(monkeypatch: pytest.MonkeyPatch) -> None:
    server = KeyServer(monkeypatch)
    assert server.knows("first") and server.knows("first")
    server.now += 3599
    # An outage does not matter while the keys are fresh.
    server.status = 503
    assert server.knows("first")
    assert server.fetches == 1
    server.now += 1
    # The keys are too old now: one try, then a short pause without more tries.
    for _ in range(20):
        with pytest.raises(ProviderError, match="^provider_unavailable$"):
            server.knows("first")
    assert server.fetches == 2
    server.status = 200
    server.now += GoogleKeys.failure_cooldown
    assert server.knows("first")
    assert server.fetches == 3


@pytest.mark.parametrize("status", [200, 503])
@pytest.mark.parametrize("expired", [False, True])
def test_google_keys_are_fetched_once_for_concurrent_sign_ins(
    monkeypatch: pytest.MonkeyPatch, status: int, expired: bool
) -> None:
    server = KeyServer(monkeypatch)
    if expired:
        assert server.knows("first")
        server.now += 3600
    before = server.fetches
    server.status, server.delay = status, 0.2
    ready = Barrier(8, timeout=5)

    def sign_in(_: int) -> bool:
        ready.wait()
        try:
            return server.knows("first")
        except ProviderError:
            return False

    with ThreadPoolExecutor(max_workers=8) as threads:
        assert list(threads.map(sign_in, range(8))) == [status == 200] * 8
    assert server.fetches == before + 1


@pytest.mark.parametrize(
    "cache_control, lifetime",
    [(None, 60), ("no-cache, max-age=0", 60), ("max-age=999999999", 86400)],
)
def test_google_key_lifetime_is_bounded(
    monkeypatch: pytest.MonkeyPatch, cache_control: str | None, lifetime: int
) -> None:
    server = KeyServer(monkeypatch)
    server.cache_control = cache_control
    assert server.knows("first")
    server.now += lifetime - 1
    assert server.knows("first") and server.fetches == 1
    server.now += 1
    assert server.knows("first") and server.fetches == 2


@pytest.mark.parametrize("status", [200, 503])
def test_unknown_google_key_refetches_at_most_once_a_minute(
    monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    server = KeyServer(monkeypatch)
    for attempt in range(20):
        assert not server.knows(f"forged-{attempt}")
    assert server.fetches == 1
    server.now += 60
    server.status = status
    refused = 0
    for attempt in range(20):
        try:
            assert not server.knows(f"forged-{attempt}")
        except ProviderError:
            refused += 1
    # After a failure nobody can tell a forged key from a new one.
    assert refused == (0 if status == 200 else 20)
    assert server.fetches == 2
    assert server.knows("first")
    # A key that Google really added is found once the minute is over.
    server.status = 200
    server.kids.append("second")
    server.now += 60
    assert server.knows("second")
    assert server.fetches == 3


def test_facebook_email_remains_unverified(monkeypatch: pytest.MonkeyPatch) -> None:
    redirect_uri = f"{origin}/api/auth/facebook/callback"

    def fake_provider(
        url: str, *, headers: dict[str, str] | None = None
    ) -> dict[str, object]:
        target = urlsplit(url)
        assert target.netloc == "graph.facebook.com"
        query = parse_qs(target.query)
        if target.path == "/v26.0/oauth/access_token":
            assert query == {
                "client_id": ["app-id"],
                "client_secret": ["app-secret-placeholder"],
                "redirect_uri": [redirect_uri],
                "code": ["authorization-code"],
            }
            return {"access_token": "access-token-placeholder"}
        assert target.path == "/v26.0/me"
        assert headers == {"Authorization": "Bearer access-token-placeholder"}
        assert query["fields"] == ["id,email"]
        assert len(query["appsecret_proof"][0]) == 64
        return {
            "id": "facebook-subject",
            "email": "buyer@example.test",
            "verified": True,
        }

    monkeypatch.setattr("tori.login_providers.provider_json", fake_provider)
    provider = FacebookLogin("app-id", "app-secret-placeholder", redirect_uri)
    authorization = urlsplit(provider.authorization_url("browser-state", "unused"))
    query = parse_qs(authorization.query)
    assert authorization.netloc == "www.facebook.com"
    assert query["state"] == ["browser-state"]
    assert query["redirect_uri"] == [redirect_uri]
    assert "client_secret" not in query
    assert provider.exchange("authorization-code", "unused") == VerifiedIdentity(
        "facebook-subject", "buyer@example.test", False
    )


def test_google_settings_and_missing_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ORIGIN", f"{origin}/")
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_SECRET", raising=False)
    with TestClient(app, base_url=origin) as client:
        response = client.get("/api/auth/google/start", follow_redirects=False)
    assert response.status_code == 303
    assert (
        response.headers["location"]
        == "/account/login?oauth_error=provider_unavailable"
    )
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "client-id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "client-secret-placeholder")
    assert login_provider("google") == GoogleLogin(
        "client-id", "client-secret-placeholder", google_callback
    )


def test_the_sign_in_page_learns_only_which_providers_are_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "FACEBOOK_APP_ID"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("FACEBOOK_APP_SECRET", "app-secret-placeholder")
    with TestClient(app, base_url=origin) as client:
        assert client.get("/api/auth/providers").json() == []
        monkeypatch.setenv("FACEBOOK_APP_ID", "app-id")
        assert client.get("/api/auth/providers").json() == ["facebook"]
        monkeypatch.setenv("GOOGLE_CLIENT_ID", "client-id")
        monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "client-secret-placeholder")
        assert client.get("/api/auth/providers").json() == ["google", "facebook"]
