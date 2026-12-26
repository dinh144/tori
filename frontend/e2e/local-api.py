import os
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Request

from tori.auth import require_origin
from tori.db import Database
from tori.fulfilment import owner_order
from tori.main import app as storefront
from tori.models import Order, Payment
from tori.payments import SessionObservation, apply_observation, payment_adapter

app = FastAPI()
app.include_router(storefront.router)


def observation(
    order: Order, payment: Payment, status: Literal["open", "paid"]
) -> SessionObservation:
    return SessionObservation(
        session_id=f"e2e-session-{order.id}",
        order_id=order.id,
        checkout_id=order.checkout_id,
        attempt_id=order.id,
        currency=payment.currency,
        amount_minor=payment.expected_minor,
        status=status,
        intent_id=f"e2e-intent-{order.id}" if status == "paid" else None,
        client_secret=str(order.id) if status == "open" else None,
    )


@dataclass(frozen=True)
class LocalSession:
    current: SessionObservation | None

    def retrieve(self, session_id: str) -> SessionObservation:
        if self.current is None or self.current.session_id != session_id:
            raise LookupError(session_id)
        return self.current


def local_session(order_id: UUID, request: Request, db: Database) -> LocalSession:
    with db.begin():
        order = owner_order(db, order_id, request, allow_grant=True)
        payment = db.get(Payment, order_id)
        if order.state != "pending" or payment is None or payment.expected_minor <= 0:
            return LocalSession(None)
        current = observation(order, payment, "open")
        if payment.provider_session_id is None:
            apply_observation(db, current)
        return LocalSession(current)


app.dependency_overrides[payment_adapter] = local_session


@app.post("/api/e2e/orders/{order_id}/capture", dependencies=[Depends(require_origin)])
def capture(order_id: UUID, request: Request, db: Database) -> dict[str, str]:
    with db.begin():
        order = owner_order(db, order_id, request, allow_grant=True)
        payment = db.get(Payment, order_id)
        if payment is None or payment.expected_minor <= 0:
            raise HTTPException(409, "Expected card payment")
        apply_observation(db, observation(order, payment, "paid"))
        return {"state": order.state}


bank_settings = {
    "TORI_BANK_BIN": "970422",
    "TORI_BANK_NAME": "Test Bank",
    "TORI_BANK_ACCOUNT": "SBSEPAYE2E000000001",
    "TORI_BANK_HOLDER": "TORI TEST",
    "SEPAY_WEBHOOK_SECRET": "e2e-only-webhook-secret",
}


@app.post("/api/e2e/bank/{state}", dependencies=[Depends(require_origin)])
def bank(state: Literal["on", "off"]) -> None:
    """Off is the normal state: each worker has its own API, so only its test sees it."""
    for name, value in bank_settings.items():
        os.environ[name] = value if state == "on" else ""
