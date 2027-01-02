import asyncio
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg.errors import UntranslatableCharacter
from sqlalchemy import Engine
from sqlalchemy.exc import DataError
from starlette.middleware.base import RequestResponseEndpoint

from tori.account import router as account_router
from tori.account_deletion import router as account_deletion_router
from tori.account_export import router as account_export_router
from tori.account_security import router as account_security_router
from tori.address_book import router as address_book_router
from tori.admin import router as admin_router
from tori.admin_catalogue_fit import router as admin_catalogue_fit_router
from tori.admin_csv import router as admin_csv_router
from tori.admin_products import router as admin_products_router
from tori.after_sale import router as after_sale_router
from tori.aftercare import router as aftercare_router
from tori.assistant import router as assistant_router
from tori.assistant_ai import internal_router as assistant_internal_router
from tori.assistant_ai import router as assistant_ai_router
from tori.assistant_budget import drop_past_days, forget_old_turns
from tori.assistant_budget import router as assistant_budget_router
from tori.assistant_desk import router as assistant_desk_router
from tori.assistant_preferences import router as assistant_preferences_router
from tori.assistant_questions import router as assistant_questions_router
from tori.auth import router as auth_router
from tori.bench import router as bench_router
from tori.bench_advice import router as bench_advice_router
from tori.booking_api import router as booking_router
from tori.builds import router as builds_router
from tori.cash import router as cash_router
from tori.catalogue import router as catalogue_router
from tori.checkout import router as checkout_router
from tori.counter import router as counter_router
from tori.db import database_engine
from tori.delivery_trips import router as delivery_trips_router
from tori.demand_forecast import router as demand_forecast_router
from tori.discussion import router as discussion_router
from tori.errors import unprocessable
from tori.exchange import ExchangeRateApi
from tori.favourites import router as favourites_router
from tori.fit import router as fit_router
from tori.fit_withdrawal import router as fit_withdrawal_router
from tori.fulfilment import router as fulfilment_router
from tori.handover import router as handover_router
from tori.hardware_fit import router as hardware_fit_router
from tori.held_refunds import router as held_refunds_router
from tori.journal import router as journal_router
from tori.knowledge import learn_meanings
from tori.label_scan import router as label_scan_router
from tori.launch import router as launch_router
from tori.mail_failures import router as mail_failures_router
from tori.maintenance import router as maintenance_router
from tori.notifications import router as notices_router
from tori.order_access import router as order_access_router
from tori.orders import expire_due
from tori.orders import router as orders_router
from tori.payments import router as payments_router
from tori.point_offers import router as point_offers_router
from tori.popularity import router as popularity_router
from tori.pre_owned import router as pre_owned_router
from tori.price_suggestions import router as price_suggestions_router
from tori.pricing_api import router as pricing_router
from tori.product_photos import router as photo_router
from tori.product_video import router as product_video_router
from tori.public_stock import router as public_stock_router
from tori.rates import refresh_daily
from tori.reconciliation import router as reconciliation_router
from tori.repair import router as repair_router
from tori.repair_payment import router as repair_payment_router
from tori.return_photos import drop_left_photos
from tori.return_photos import router as return_photos_router
from tori.revenue import router as revenue_router
from tori.revenue_query import router as revenue_query_router
from tori.reviews import router as reviews_router
from tori.rewards import router as rewards_router
from tori.rides import router as rides_router
from tori.search_misses import drop_old_misses
from tori.search_misses import router as search_misses_router
from tori.sepay import fetch_missed
from tori.sepay import router as sepay_router
from tori.service_history import router as service_history_router
from tori.setups import router as setups_router
from tori.size_exchange import expire_exchanges
from tori.staff_ai import router as staff_ai_router
from tori.staff_desk import router as staff_desk_router
from tori.staff_invites import router as staff_invites_router
from tori.staff_operations import router as staff_operations_router
from tori.stock_alerts import drop_past_alerts
from tori.stock_alerts import router as stock_alerts_router
from tori.suggestions import router as suggestions_router
from tori.support import router as support_router
from tori.warranty import router as warranty_router
from tori.workshop_advice import router as workshop_advice_router
from tori.workshop_report import router as workshop_report_router


def expire_cash_orders(engine: Engine) -> None:
    # No limit: orders that keep failing must not crowd out later ones.
    expire_due(engine, limit=None, cash_only=True)


async def sweep() -> None:
    while True:
        await asyncio.sleep(30)
        for job in (
            fetch_missed,
            expire_cash_orders,
            expire_exchanges,
            drop_left_photos,
            learn_meanings,
            drop_past_days,
            drop_past_alerts,
            forget_old_turns,
            drop_old_misses,
        ):
            try:
                await asyncio.to_thread(job, database_engine())
            except Exception as error:  # noqa: BLE001 - keep doing the other jobs
                logging.getLogger(__name__).error(
                    "Sweep failed: job=%s error=%s", job.__name__, type(error).__name__
                )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    tasks = [asyncio.create_task(sweep())]
    if os.environ.get("TORI_REFRESH_RATES") == "1":
        tasks.append(
            asyncio.create_task(refresh_daily(database_engine(), ExchangeRateApi()))
        )
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        for task in tasks:
            with suppress(asyncio.CancelledError):
                await task


# Routes and their helpers also refuse with a code or a sentence (tori/errors.py).
app = FastAPI(title="Tori", lifespan=lifespan, responses=unprocessable)
app.include_router(auth_router, prefix="/api")
app.include_router(account_router, prefix="/api")
app.include_router(account_security_router, prefix="/api")
app.include_router(account_export_router, prefix="/api")
app.include_router(account_deletion_router, prefix="/api")
app.include_router(address_book_router, prefix="/api")
app.include_router(stock_alerts_router, prefix="/api")
app.include_router(order_access_router, prefix="/api")
app.include_router(admin_router, prefix="/api")
app.include_router(admin_catalogue_fit_router, prefix="/api")
app.include_router(photo_router, prefix="/api")
app.include_router(product_video_router, prefix="/api")
app.include_router(admin_csv_router, prefix="/api")
app.include_router(admin_products_router, prefix="/api")
app.include_router(catalogue_router, prefix="/api")
app.include_router(popularity_router, prefix="/api")
app.include_router(search_misses_router, prefix="/api")
app.include_router(public_stock_router, prefix="/api")
app.include_router(fit_router, prefix="/api")
app.include_router(hardware_fit_router, prefix="/api")
app.include_router(bench_router, prefix="/api")
app.include_router(bench_advice_router, prefix="/api")
app.include_router(fit_withdrawal_router, prefix="/api")
app.include_router(checkout_router, prefix="/api")
app.include_router(setups_router, prefix="/api")
app.include_router(orders_router, prefix="/api")
app.include_router(fulfilment_router, prefix="/api")
app.include_router(pricing_router, prefix="/api")
app.include_router(price_suggestions_router, prefix="/api")
app.include_router(payments_router, prefix="/api")
app.include_router(sepay_router, prefix="/api")
app.include_router(aftercare_router, prefix="/api")
app.include_router(return_photos_router, prefix="/api")
app.include_router(cash_router, prefix="/api")
app.include_router(counter_router, prefix="/api")
app.include_router(held_refunds_router, prefix="/api")
app.include_router(delivery_trips_router, prefix="/api")
app.include_router(repair_router, prefix="/api")
app.include_router(repair_payment_router, prefix="/api")
app.include_router(booking_router, prefix="/api")
app.include_router(staff_desk_router, prefix="/api")
app.include_router(staff_invites_router, prefix="/api")
app.include_router(staff_operations_router, prefix="/api")
app.include_router(revenue_router, prefix="/api")
app.include_router(revenue_query_router, prefix="/api")
app.include_router(reconciliation_router, prefix="/api")
app.include_router(workshop_report_router, prefix="/api")
app.include_router(mail_failures_router, prefix="/api")
app.include_router(assistant_router, prefix="/api")
app.include_router(assistant_ai_router, prefix="/api")
app.include_router(assistant_internal_router)
app.include_router(assistant_budget_router, prefix="/api")
app.include_router(assistant_desk_router, prefix="/api")
app.include_router(assistant_preferences_router, prefix="/api")
app.include_router(assistant_questions_router, prefix="/api")
app.include_router(support_router, prefix="/api")
app.include_router(staff_ai_router, prefix="/api")
app.include_router(reviews_router, prefix="/api")
app.include_router(handover_router, prefix="/api")
app.include_router(journal_router, prefix="/api")
app.include_router(launch_router, prefix="/api")
app.include_router(builds_router, prefix="/api")
app.include_router(favourites_router, prefix="/api")
app.include_router(notices_router, prefix="/api")
app.include_router(rides_router, prefix="/api")
app.include_router(discussion_router, prefix="/api")
app.include_router(rewards_router, prefix="/api")
app.include_router(point_offers_router, prefix="/api")
app.include_router(warranty_router, prefix="/api")
app.include_router(after_sale_router, prefix="/api")
app.include_router(pre_owned_router, prefix="/api")
app.include_router(workshop_advice_router, prefix="/api")
app.include_router(maintenance_router, prefix="/api")
app.include_router(service_history_router, prefix="/api")
app.include_router(demand_forecast_router, prefix="/api")
app.include_router(suggestions_router, prefix="/api")
app.include_router(label_scan_router, prefix="/api")


@app.middleware("http")
async def private_response(
    request: Request, call_next: RequestResponseEndpoint
) -> Response:
    response = await call_next(request)
    path = request.url.path
    if path.endswith(("/reviews", "/video")) or path.startswith(
        (
            "/api/auth/",
            "/api/me",
            "/api/logout",
            "/api/cart",
            "/api/orders",
            "/api/bookings/",
            "/api/order-access",
            "/api/order-claims",
            "/api/chat",
            "/api/recommendations",
            "/api/support",
            "/api/admin/brands",
            "/api/admin/pre-owned",
            "/api/admin/tags",
            "/api/admin/size-rules",
            "/api/admin/bikes/",
            "/api/admin/fit-rules",
            "/api/admin/reviews/",
            "/api/admin/journal",
            "/api/journal",
        )
    ):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, error: RequestValidationError) -> Response:
    # Never `input` or `ctx`: they repeat names, addresses and passwords.
    return JSONResponse(
        status_code=422,
        content={
            "detail": [
                {key: issue[key] for key in ("type", "loc", "msg")}
                for issue in error.errors()
            ]
        },
    )


@app.exception_handler(DataError)
async def nul_text(request: Request, error: DataError) -> Response:
    # psycopg refuses NUL in text parameters before the query is sent, and PostgreSQL
    # refuses it in JSON; the session rolls back, so this is bad input, not a server
    # fault. Other data errors stay 500.
    if not isinstance(
        error.orig, UntranslatableCharacter
    ) and "cannot contain NUL" not in str(error.orig):
        raise error
    return JSONResponse(
        status_code=422,
        content={
            "detail": [
                {"type": "nul_character", "loc": [], "msg": "Text cannot contain NUL"}
            ]
        },
    )


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
