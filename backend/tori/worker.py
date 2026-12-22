import logging
import os
import signal
from collections.abc import Callable
from threading import Event

from sqlalchemy.exc import SQLAlchemyError

from tori.db import database_engine
from tori.payments import payment_tick
from tori.stripe_adapter import StripeAdapter
from tori.vnpay import VnpayClient, vnpay_settings
from tori.vnpay_payments import vnpay_tick

log = logging.getLogger(__name__)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        vnpay = vnpay_settings()
        key = os.environ.get("STRIPE_SECRET_KEY", "")
        adapter = StripeAdapter(key) if key or vnpay is None else None
        engine = database_engine()
    except (KeyError, RuntimeError, ValueError, SQLAlchemyError):
        log.error(
            "Configure DATABASE_URL and a Stripe test secret key or the VNPay sandbox "
            "settings, unset STRIPE_LOG and leave VNPAY_BASE_URL empty, before starting "
            "the worker"
        )
        return 1

    ticks: list[Callable[[], None]] = []
    if adapter is not None:
        ticks.append(lambda: payment_tick(engine, adapter, refunds=adapter, limit=10))
    if vnpay is not None:
        client = VnpayClient(vnpay)
        ticks.append(lambda: vnpay_tick(engine, client, limit=10))

    stop = Event()

    def request_stop(signum: int, frame: object) -> None:
        stop.set()

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    log.info("Payment worker started (test mode)")
    try:
        while not stop.is_set():
            for tick in ticks:
                try:
                    tick()
                except Exception as error:  # noqa: BLE001 - keep serving other payments
                    # The type only: a message can carry provider or customer data.
                    log.error(
                        "Payment worker failed: %s; will retry", type(error).__name__
                    )
            stop.wait(5)
    finally:
        engine.dispose()
        log.info("Payment worker stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
