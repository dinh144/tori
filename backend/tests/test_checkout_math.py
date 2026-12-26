from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import HTTPException

from tori.checkout import CartItem, CartView, QuoteRequest, StoreStock, quote_view
from tori.discounts import DiscountTerms, discount_total
from tori.models import (
    DeliveryCoverage,
    DiscountCode,
    DiscountPolicy,
    ExchangeRate,
    RewardRule,
    ShippingWeightBand,
)
from tori.workshop import ServiceOffer


@pytest.mark.parametrize(
    ("price", "quantity", "points", "reward", "total"),
    [(1124, 10, 5600, 20, 100), (124, 10, 600, 2, 88), (374, 1, 187, 0, 0)],
)
def test_usd_rewards_respect_the_minor_unit_cap(
    price: int, quantity: int, points: int, reward: int, total: int
) -> None:
    now = datetime.now(UTC)
    data = QuoteRequest(
        checkout_id=uuid4(),
        revision=1,
        locale="en",
        delivery_locality="ha-noi",
        delivery_address="Example address",
        reward_points=points,
    )
    stock = StoreStock(store_id=1, available=quantity, revision=1)
    stock._lots["unverified"] = quantity
    cart = CartView(
        checkout_id=data.checkout_id,
        revision=1,
        server_time=now,
        lines=[
            CartItem(
                sku="test",
                size=None,
                finish=None,
                options={},
                quantity=quantity,
                unit_vnd=price,
                variant_revision=1,
                weight_grams=10,
                stock=[stock],
            )
        ],
    )
    services: list[ServiceOffer] = []
    args = (
        data,
        cart,
        ExchangeRate(vnd_per_usd=Decimal(25_000), effective_on=now.date()),
        [
            DeliveryCoverage(
                store_id=1, lead_days=1, service_days=list(range(7)), revision=1
            )
        ],
        [ShippingWeightBand(max_weight_grams=1000, fee_vnd=20_000, revision=1)],
        DiscountTerms(DiscountPolicy(cap_bps=10_000, revision=1), []),
        now,
        services,
        RewardRule(redeem_vnd=1, min_points=1, max_percent=50, max_vnd=10_000),
    )
    if reward:
        offer = quote_view(*args)
        assert offer.reward_minor == reward
        assert offer.total_minor == total
    else:
        with pytest.raises(HTTPException) as refused:
            quote_view(*args)
        detail: object = refused.value.detail
        assert detail == {"code": "reward_below_minimum", "revision": 1}


def test_full_discount_covers_per_unit_usd_rounding() -> None:
    now = datetime.now(UTC)
    terms = DiscountTerms(
        DiscountPolicy(cap_bps=10_000),
        [
            DiscountCode(
                code="FREE",
                kind="percent",
                value=10_000,
                active=True,
                stackable=True,
                starts_at=now,
                revision=1,
            )
        ],
    )
    rate = ExchangeRate(vnd_per_usd=Decimal(25_000))
    assert discount_total(terms, now, 126_250, 510, rate)[0] == 510
    assert discount_total(terms, now, 126_250, 126_250, None)[0] == 126_250


def test_a_code_with_an_end_date_works_until_its_end() -> None:
    start, second = datetime(2026, 12, 1, tzinfo=UTC), timedelta(seconds=1)
    end = start + timedelta(days=30)
    code = DiscountCode(code="XMAS", kind="percent", value=1_000, revision=1)
    code.active, code.starts_at, code.ends_at = True, start, end
    terms = DiscountTerms(DiscountPolicy(cap_bps=10_000), [code])
    for now in (start, end - second):
        assert discount_total(terms, now, 100_000, 100_000, None)[0] == 10_000
    for now in (start - second, end):
        with pytest.raises(HTTPException):
            discount_total(terms, now, 100_000, 100_000, None)
