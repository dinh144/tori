from unittest.mock import patch

import httpx
import pytest
from pydantic import ValidationError

from tori import push
from tori.notifications import Subscribe


def subscription(endpoint: str) -> Subscribe:
    return Subscribe.model_validate(
        {"endpoint": endpoint, "keys": {"p256dh": "fixture", "auth": "fixture"}}
    )


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://fcm.googleapis.com/fcm/send/fixture",
        "https://updates.push.services.mozilla.com/wpush/v2/fixture",
        "https://FCM.GOOGLEAPIS.COM:443/fcm/send/fixture",
    ],
)
def test_supported_push_subscription(endpoint: str) -> None:
    assert subscription(endpoint).endpoint == str(httpx.URL(endpoint))


@pytest.mark.parametrize(
    "endpoint",
    [
        "not a URL",
        "https://[invalid",
        "http://fcm.googleapis.com/fixture",
        "https://push.example.test/fixture",
        "https://fcm.googleapis.com.example.test/fixture",
        "https://fcm.googleapis.com:8443/fixture",
        "https://user@fcm.googleapis.com/fixture",
        "https://@fcm.googleapis.com/fixture",
        "https://fcm.googleapis.com/fixture#",
    ],
)
def test_unsupported_push_subscription_never_sends(endpoint: str) -> None:
    with pytest.raises(ValidationError, match="Unsupported push endpoint"):
        subscription(endpoint)
    with (
        patch.object(push, "_private_key", object()),
        patch.object(push, "_encrypt") as encrypt,
        patch.object(httpx, "post") as post,
    ):
        push.send_push(endpoint, "fixture", "fixture", {})
    encrypt.assert_not_called()
    post.assert_not_called()


def test_push_does_not_follow_redirects() -> None:
    endpoint = "https://fcm.googleapis.com/fcm/send/fixture"
    requests: list[httpx.URL] = []

    def redirect(request: httpx.Request) -> httpx.Response:
        requests.append(request.url)
        return httpx.Response(307, headers={"Location": "/redirected"})

    with (
        httpx.Client(transport=httpx.MockTransport(redirect)) as client,
        patch.object(push, "_private_key", object()),
        patch.object(push, "_encrypt", return_value=(b"fixture", b"")),
        patch.object(push, "_vapid_token", return_value="fixture"),
        patch.object(httpx, "post") as post,
    ):
        post.side_effect = lambda url, trust_env, **kwargs: client.post(url, **kwargs)
        push.send_push(endpoint, "Zml4dHVyZQ", "Zml4dHVyZQ", {})
        assert post.call_args.kwargs["follow_redirects"] is False
        assert post.call_args.kwargs["trust_env"] is False
    assert requests == [httpx.URL(endpoint)]


def test_blank_vapid_subject_uses_the_origin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(push, "_private_key", None)
    monkeypatch.setattr(push, "_public_key_bytes", b"")
    monkeypatch.setattr(push, "_vapid_subject", "")
    monkeypatch.setenv("VAPID_PRIVATE_KEY", "AQ")
    monkeypatch.setenv("VAPID_SUBJECT", "")
    monkeypatch.setenv("APP_ORIGIN", "https://shop.example.test")
    push._load_vapid()
    assert push._vapid_subject == "https://shop.example.test"


@pytest.mark.parametrize(
    ("status", "result"),
    [(201, "sent"), (410, "gone"), (503, "retry"), (None, "retry")],
)
def test_push_transport_distinguishes_retryable_failures(
    status: int | None, result: str
) -> None:
    def respond(*args: object, **kwargs: object) -> httpx.Response:
        if status is None:
            raise httpx.ReadTimeout("timed out")
        return httpx.Response(status)

    with (
        patch.object(push, "_private_key", object()),
        patch.object(push, "_encrypt", return_value=(b"fixture", b"")),
        patch.object(push, "_vapid_token", return_value="fixture"),
        patch.object(httpx, "post", side_effect=respond),
    ):
        assert (
            push.send_push("https://fcm.googleapis.com/fixture", "", "", {}) == result
        )
