import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any, Literal, cast
from uuid import UUID

import stripe
from stripe.params.checkout import SessionCreateParams

from tori.payments import (
    CreationRejected,
    ProviderEvent,
    SessionObservation,
    SettlementMismatch,
)
from tori.refunds import ChargeSnapshot, ProviderRefund, RefundStatus
from tori.stripe_request import stripe_ready

api_version = "2026-12-16.endive"
signature_tolerance = 300
log = logging.getLogger(__name__)
# Below WARNING the SDK logs response bodies, which include client secrets.
logging.getLogger("stripe").setLevel(logging.WARNING)


@contextmanager
def provider_call(*, creating_session: bool = False) -> Iterator[None]:
    """Every method that reads a Stripe response runs inside this guard."""
    try:
        yield
    except stripe.InvalidRequestError as error:
        # Only a 400 proves that no session exists for this key. The SDK reports
        # key conflicts, rate limits, 5xx and lost responses as other errors.
        if creating_session and error.http_status == 400:
            log.warning(
                "Stripe rejected a Checkout Session: code=%s param=%s",
                error.code,
                error.param,
            )
            raise CreationRejected() from None
        raise OSError("Stripe rejected the request") from None
    except stripe.StripeError:
        raise OSError("Stripe request failed") from None
    except (AttributeError, KeyError, TypeError):
        raise ValueError("Malformed Stripe object") from None


def require_test(obj: stripe.StripeObject, *, declares_mode: bool = True) -> None:
    if getattr(obj, "livemode", None if declares_mode else False) is not False:
        raise ValueError("Expected a Stripe test-mode object")


def related_id(value: str | stripe.StripeObject | None) -> str:
    if isinstance(value, stripe.StripeObject):
        require_test(value, declares_mode=False)
        value = getattr(value, "id", None)
    if not isinstance(value, str) or not value:
        raise ValueError("Missing Stripe object reference")
    return value


class StripeAdapter:
    def __init__(self, key: str, webhook_secret: str = "") -> None:
        if not stripe_ready(key):
            raise ValueError("Stripe requires a test secret key and no STRIPE_LOG")
        self.webhook_secret = webhook_secret
        self.client = stripe.StripeClient(
            key,
            stripe_version=api_version,
            http_client=stripe.RequestsClient(timeout=10),
        )

    def verify(self, body: bytes, signature: str, now: datetime) -> ProviderEvent:
        if (
            not self.webhook_secret.startswith("whsec_")
            or len(self.webhook_secret) <= 6
        ):
            raise LookupError("Stripe webhook secret is not configured")
        try:
            timestamps = [
                int(value)
                for name, _, value in (
                    part.partition("=") for part in signature.split(",")
                )
                if name == "t"
            ]
            if (
                len(timestamps) != 1
                or abs(now.timestamp() - timestamps[0]) > signature_tolerance
            ):
                raise ValueError("Invalid Stripe signature timestamp")
            stripe.WebhookSignature.verify_header(body, signature, self.webhook_secret)
            event = json.loads(body.decode("utf-8"))
            obj = event["data"]["object"]
            if (
                event["livemode"] is not False
                or event["object"] != "event"
                or obj.get("livemode", False) is not False
            ):
                raise ValueError("Expected a Stripe test-mode snapshot event")
            return ProviderEvent(
                id=event["id"], kind=event["type"], object_id=obj["id"]
            )
        except (
            stripe.SignatureVerificationError,
            AttributeError,
            KeyError,
            TypeError,
            OverflowError,
        ):
            raise ValueError("Invalid Stripe event") from None

    @provider_call()
    def _observe(self, session: stripe.checkout.Session) -> SessionObservation:
        require_test(session)
        if session.mode != "payment" or session.ui_mode != "elements":
            raise ValueError("Unexpected Stripe Checkout mode")
        metadata = session.metadata
        if metadata is None:
            raise ValueError("Missing Stripe Checkout metadata")
        try:
            order_id = UUID(metadata["order_id"])
            checkout_id = UUID(metadata["checkout_id"])
            attempt_id = UUID(metadata["attempt_id"])
        except (KeyError, TypeError, AttributeError):
            raise ValueError("Invalid Stripe Checkout metadata") from None
        if (
            session.client_reference_id != str(order_id)
            or session.currency is None
            or session.amount_total is None
        ):
            raise ValueError("Incomplete Stripe Checkout Session")

        intent = session.payment_intent
        if isinstance(intent, str):
            intent = self.client.v1.payment_intents.retrieve(intent)
        if intent is not None:
            require_test(intent)
            settled = intent.status == "succeeded"
            if (
                intent.currency != session.currency
                or intent.amount != session.amount_total
                or (settled and intent.amount_received != session.amount_total)
            ):
                # `succeeded` is final, so a different amount will not correct itself.
                raise (SettlementMismatch if settled else ValueError)(
                    "Stripe PaymentIntent does not match its Checkout Session"
                )

        status: Literal["open", "processing", "paid", "expired"]
        if session.payment_status == "paid":
            if intent is None or intent.status != "succeeded":
                raise OSError("Stripe payment has not settled yet")
            status = "paid"
        elif session.status == "expired":
            status = "expired"
        elif session.status == "complete" or (
            intent is not None
            and intent.status in ("processing", "succeeded", "requires_capture")
        ):
            status = "processing"
        elif session.status == "open":
            status = "open"
        else:
            raise ValueError("Unknown Stripe Checkout status")
        return SessionObservation(
            session_id=session.id,
            order_id=order_id,
            checkout_id=checkout_id,
            attempt_id=attempt_id,
            currency=session.currency.upper(),
            amount_minor=session.amount_total,
            status=status,
            intent_id=intent.id if intent is not None else None,
            client_secret=session.client_secret if status == "open" else None,
            # An expired session takes no new attempt; one that runs may still finish.
            definitive_no_capture=status == "expired"
            and (
                intent is None
                or intent.status in ("canceled", "requires_payment_method")
            ),
        )

    @provider_call()
    def create(self, request: dict[str, Any], key: str) -> SessionObservation:
        params = {
            **request,
            "expand": ["payment_intent"],
            "adaptive_pricing": {"enabled": False},
        }
        if "payment_method_types" in params:
            params["allowed_payment_method_types"] = params.pop("payment_method_types")
        with provider_call(creating_session=True):
            session = self.client.v1.checkout.sessions.create(
                cast(SessionCreateParams, params),
                options={"idempotency_key": key},
            )
        return self._observe(session)

    @provider_call()
    def find(self, order_id: UUID) -> SessionObservation | None:
        sessions = self.client.v1.checkout.sessions.list({"limit": 100})
        for session in sessions.auto_paging_iter():
            require_test(session)
            if session.client_reference_id == str(order_id):
                return self.retrieve(session.id)
        return None

    @provider_call()
    def retrieve(self, session_id: str) -> SessionObservation:
        session = self.client.v1.checkout.sessions.retrieve(
            session_id, {"expand": ["payment_intent"]}
        )
        if session.id != session_id:
            raise ValueError("Unexpected Stripe Checkout Session")
        return self._observe(session)

    @provider_call()
    def expire(self, session_id: str) -> None:
        try:
            with provider_call():
                session = self.client.v1.checkout.sessions.expire(session_id)
                require_test(session)
        except OSError:
            if self.retrieve(session_id).status == "open":
                raise

    @provider_call()
    def observe_event(self, event: ProviderEvent) -> SessionObservation:
        if event.kind.startswith("checkout.session."):
            return self.retrieve(event.object_id)
        if event.kind.startswith("payment_intent."):
            sessions = self.client.v1.checkout.sessions.list(
                {"payment_intent": event.object_id, "limit": 2}
            )
            if not sessions.data:
                raise LookupError(
                    "Stripe PaymentIntent not linked to a Checkout Session yet"
                )
            if len(sessions.data) != 1 or sessions.has_more:
                raise ValueError(
                    "Multiple Stripe Checkout Sessions for a PaymentIntent"
                )
            require_test(sessions.data[0])
            return self.retrieve(sessions.data[0].id)
        raise ValueError("Unsupported Stripe payment event")

    @staticmethod
    @provider_call()
    def _refund(refund: stripe.Refund, intent_id: str) -> ProviderRefund:
        require_test(refund, declares_mode=False)
        if related_id(refund.payment_intent) != intent_id or refund.amount <= 0:
            raise ValueError("Unexpected Stripe refund")
        status = refund.status
        if status not in (
            "pending",
            "requires_action",
            "succeeded",
            "failed",
            "canceled",
        ):
            status = "unknown"
        return ProviderRefund(
            refund.id,
            getattr(refund.metadata, "tori_refund_key", None),
            refund.amount,
            cast(RefundStatus, status),
            datetime.fromtimestamp(refund.created, UTC),
        )

    @provider_call()
    def check_charge(self, intent_id: str) -> ChargeSnapshot:
        intent = self.client.v1.payment_intents.retrieve(
            intent_id, {"expand": ["latest_charge"]}
        )
        require_test(intent)
        charge = intent.latest_charge
        if isinstance(charge, str):
            charge = self.client.v1.charges.retrieve(charge)
        if charge is None:
            raise LookupError("Stripe PaymentIntent has no charge yet")
        require_test(charge)
        if (
            intent.id != intent_id
            or intent.status != "succeeded"
            or related_id(charge.payment_intent) != intent_id
            or not charge.captured
            or charge.currency != intent.currency
            or charge.amount_captured != intent.amount_received
        ):
            raise ValueError("Unexpected Stripe Charge")
        refunds = tuple(
            self._refund(refund, intent_id)
            for refund in self.client.v1.refunds.list(
                {"charge": charge.id, "limit": 100}
            ).auto_paging_iter()
        )
        disputes = self.client.v1.disputes.list({"charge": charge.id, "limit": 100})
        blocked = charge.disputed
        for dispute in disputes.auto_paging_iter():
            require_test(dispute, declares_mode=False)
            if (
                related_id(dispute.charge) != charge.id
                or related_id(dispute.payment_intent) != intent_id
            ):
                raise ValueError("Unexpected Stripe dispute")
            blocked = not dispute.is_charge_refundable or dispute.status not in (
                "won",
                "warning_closed",
                "prevented",
            )
            if blocked:
                break
        return ChargeSnapshot(
            intent_id, charge.currency.upper(), charge.amount_captured, blocked, refunds
        )

    @provider_call()
    def submit(self, intent_id: str, amount_minor: int, key: str) -> ProviderRefund:
        refund = self.client.v1.refunds.create(
            {
                "payment_intent": intent_id,
                "amount": amount_minor,
                "metadata": {"tori_refund_key": key},
            },
            options={"idempotency_key": key},
        )
        return self._refund(refund, intent_id)

    @provider_call()
    def refund_event_intent(self, kind: str, object_id: str) -> str:
        match kind:
            case "charge.refunded":
                obj = self.client.v1.charges.retrieve(object_id)
                require_test(obj)
                return related_id(obj.payment_intent)
            case _ if kind.startswith("charge.dispute."):
                dispute = self.client.v1.disputes.retrieve(object_id)
                require_test(dispute, declares_mode=False)
                return related_id(dispute.payment_intent)
            case _ if kind.startswith("refund.") or kind == "charge.refund.updated":
                refund = self.client.v1.refunds.retrieve(object_id)
                require_test(refund, declares_mode=False)
                return related_id(refund.payment_intent)
        raise ValueError("Unsupported Stripe refund event")
