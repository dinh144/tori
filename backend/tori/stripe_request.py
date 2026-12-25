import os
from typing import TypedDict
from uuid import UUID

from tori.checkout import QuoteView, positive_lines


class ProductData(TypedDict):
    name: str


class PriceData(TypedDict):
    currency: str
    unit_amount: int
    product_data: ProductData


class LineItem(TypedDict):
    price_data: PriceData
    quantity: int


def is_test_secret_key(key: str) -> bool:
    return key.startswith(("sk_test_", "rk_test_")) and bool(key[8:])


def stripe_ready(key: str) -> bool:
    # Any STRIPE_LOG level makes the SDK print provider data straight to stderr.
    return is_test_secret_key(key) and not os.environ.get("STRIPE_LOG")


def session_request(
    order_id: UUID, quote: QuoteView, labels: dict[str, str], customer_email: str
) -> dict[str, object]:
    currency = quote.currency.lower()
    amounts = {} if quote.deposit_minor else positive_lines(quote.allocations)
    lines: list[LineItem] = [
        {
            "price_data": {
                "currency": currency,
                "unit_amount": amount,
                "product_data": {"name": labels.get(sku, sku)},
            },
            "quantity": quantity,
        }
        for (sku, amount), quantity in sorted(amounts.items())
    ]
    lines.extend(
        {
            "price_data": {
                "currency": currency,
                "unit_amount": service.net_minor,
                "product_data": {"name": service.name},
            },
            "quantity": 1,
        }
        for service in quote.services
        if service.net_minor > 0
    )
    if quote.fee_minor:
        lines.append(
            {
                "price_data": {
                    "currency": currency,
                    "unit_amount": quote.fee_minor,
                    "product_data": {
                        "name": "Delivery" if currency == "usd" else "Giao hàng"
                    },
                },
                "quantity": 1,
            }
        )
    if quote.deposit_minor:
        lines.append(
            {
                "price_data": {
                    "currency": currency,
                    "unit_amount": quote.deposit_minor,
                    "product_data": {
                        # Stripe shows it in the language of the order, always Vietnamese.
                        "name": "Đặt cọc 10% cho đơn hàng Tori"
                    },
                },
                "quantity": 1,
            }
        )
    assert (
        sum(line["price_data"]["unit_amount"] * line["quantity"] for line in lines)
        == (quote.deposit_minor or quote.total_minor)
        > 0
    )
    origin = os.environ.get("APP_ORIGIN", "http://localhost:5173").rstrip("/")
    identifiers = {
        "checkout_id": str(quote.checkout_id),
        "order_id": str(order_id),
        "attempt_id": str(order_id),
    }
    return {
        "mode": "payment",
        "ui_mode": "elements",
        "currency": currency,
        "allowed_payment_method_types": ["card"],
        "customer_email": customer_email,
        "line_items": lines,
        "automatic_tax": {"enabled": False},
        "allow_promotion_codes": False,
        "return_url": f"{origin}/orders/{order_id}",
        "client_reference_id": str(order_id),
        "metadata": identifiers,
        "payment_intent_data": {"metadata": identifiers},
    }
