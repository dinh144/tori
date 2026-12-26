"""tori.main:app for Schemathesis: the e2e Stripe stand-in, loopback-only sockets and
a new client address for every request.

Not a test module, so the default pytest run never collects it. The fuzz job loads it
with `schemathesis run --app tests.fuzz.st_app:app`.
"""

import importlib.util
import ipaddress
import itertools
import os
import socket
import sys
from pathlib import Path
from typing import Any

_connect = socket.socket.connect
_getaddrinfo = socket.getaddrinfo


def _loopback(host: object) -> bool:
    if isinstance(host, bytes):
        host = host.decode()
    if not isinstance(host, str) or host in ("localhost", ""):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def guarded_connect(self: socket.socket, address: Any) -> None:
    if self.family in (socket.AF_INET, socket.AF_INET6) and not _loopback(address[0]):
        print(f"BLOCKED_OUTBOUND connect {address}", file=sys.stderr, flush=True)
        raise ConnectionRefusedError(f"blocked outbound {address}")
    _connect(self, address)


def guarded_getaddrinfo(host: Any, *args: Any, **kwargs: Any) -> Any:
    if not _loopback(host):
        print(f"BLOCKED_OUTBOUND dns {host}", file=sys.stderr, flush=True)
        raise socket.gaierror(f"blocked outbound dns {host}")
    return _getaddrinfo(host, *args, **kwargs)


# Installed before the app is imported, so no provider client can connect out first. A
# proxy on this machine would lead around them.
for name in ("https_proxy", "http_proxy", "all_proxy"):
    os.environ.pop(name, None)
    os.environ.pop(name.upper(), None)
socket.socket.connect = guarded_connect  # type: ignore[method-assign,assignment]
socket.getaddrinfo = guarded_getaddrinfo

from sqlalchemy.orm import Session
from starlette.types import ASGIApp, Receive, Scope, Send

from tori.db import database_engine
from tori.held_refunds import refund_provider
from tori.main import app
from tori.models import CaptureDecision, Payment
from tori.payments import payment_adapter
from tori.refunds import ChargeSnapshot

_spec = importlib.util.spec_from_file_location(
    "local_api", Path(__file__).resolve().parents[3] / "frontend/e2e/local-api.py"
)
assert _spec and _spec.loader
_local = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_local)
app.dependency_overrides[payment_adapter] = _local.local_session
# Bank transfer is off without settings, and its webhook then answers 503 to everything.
os.environ.update(_local.bank_settings)


class NoRefundYet:
    """The card company for a refund that staff close: the payment is whole."""

    def check_charge(self, intent_id: str) -> ChargeSnapshot:
        with Session(database_engine()) as db:
            capture = db.get_one(CaptureDecision, intent_id)
            currency = db.get_one(Payment, capture.order_id).currency
            return ChargeSnapshot(
                intent_id, currency, capture.amount_minor, False, refunds=()
            )


app.dependency_overrides[refund_provider] = NoRefundYet


class NewAddress:
    """No request spends the per-address limits of another.

    Replacing tori.auth.client_address is not enough: hooks.py loads first and imports
    tori.main, so tori.booking_api already holds the original.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.hosts = itertools.count(int(ipaddress.IPv4Address("10.0.0.1")))

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            host = str(ipaddress.IPv4Address(next(self.hosts)))
            scope = {**scope, "client": (host, 0)}
        await self.app(scope, receive, send)


app.add_middleware(NewAddress)
