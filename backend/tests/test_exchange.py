import asyncio
import json
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from http.client import IncompleteRead
from io import BytesIO

import pytest
from sqlalchemy import Engine, create_engine

from tori import exchange
from tori.exchange import ExchangeRateApi
from tori.models import ExchangeRate
from tori.rates import RateObservation, RateProvider, charge_minor, refresh_daily


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ('{"VND": 25781.125}', Decimal("25781.125")),
        ('{"VND": -1}', None),
        ('{"VND": 0}', None),
        ('{"VND": NaN}', None),
        ('{"VND": true}', None),
        ("{}", None),
        ("null", None),
    ],
)
def test_provider_parses_published_contract(
    monkeypatch: pytest.MonkeyPatch, data: str, expected: Decimal | None
) -> None:
    def fake_open(url: str, timeout: int) -> BytesIO:
        assert url == ExchangeRateApi.url
        assert timeout == 5
        return BytesIO(
            (
                '{"result":"success","base_code":"USD","time_last_update_unix":'
                f'1797292800,"rates":{data}}}'
            ).encode()
        )

    monkeypatch.setattr(exchange, "urlopen", fake_open)
    if expected is None:
        with pytest.raises(ValueError):
            ExchangeRateApi().fetch()
    else:
        assert ExchangeRateApi().fetch() == RateObservation(
            "ExchangeRate-API", date(2026, 12, 15), expected
        )


@pytest.mark.parametrize("wrong", [{"result": "error"}, {"base_code": "EUR"}])
def test_provider_refuses_an_error_or_another_currency(
    monkeypatch: pytest.MonkeyPatch, wrong: dict[str, str]
) -> None:
    answer = {"result": "success", "base_code": "USD", "rates": {"VND": 25_000}}
    body = json.dumps({**answer, "time_last_update_unix": 1797292800, **wrong}).encode()
    monkeypatch.setattr(exchange, "urlopen", lambda url, timeout: BytesIO(body))
    with pytest.raises(ValueError, match="Invalid exchange-rate response"):
        ExchangeRateApi().fetch()


def test_provider_exposes_network_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    def offline(url: str, timeout: int) -> BytesIO:
        raise OSError("offline")

    monkeypatch.setattr(exchange, "urlopen", offline)
    with pytest.raises(OSError, match="offline"):
        ExchangeRateApi().fetch()


def test_daily_refresh_retries_truncated_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class TruncatedResponse(BytesIO):
        def read(self, size: int | None = -1, /) -> bytes:
            raise IncompleteRead(b"")

    monkeypatch.setattr(
        exchange, "urlopen", lambda *args, **kwargs: TruncatedResponse()
    )
    waits: list[float] = []

    async def run_inline(
        refresh: Callable[[Engine, RateProvider], bool],
        engine: Engine,
        adapter: RateProvider,
    ) -> bool:
        return refresh(engine, adapter)

    async def sleep(seconds: float) -> None:
        waits.append(seconds)
        if len(waits) == 2:
            raise asyncio.CancelledError

    monkeypatch.setattr(asyncio, "to_thread", run_inline)
    monkeypatch.setattr(asyncio, "sleep", sleep)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(refresh_daily(create_engine("sqlite://"), ExchangeRateApi()))
    assert len(waits) == 2 and all(0 < seconds <= 300 for seconds in waits)


def test_positive_vnd_converts_to_at_least_one_cent() -> None:
    rate = ExchangeRate(vnd_per_usd=Decimal(25_000))
    assert charge_minor(100, rate) == 1
    assert charge_minor(0, rate) == 0
    assert charge_minor(100, None) == 100
