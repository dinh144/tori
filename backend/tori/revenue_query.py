"""Let an admin ask a revenue question in natural language.

The model picks a predefined computation and a date range; it never
writes SQL or invents numbers. The result comes from `revenue_report`.
"""

import logging
import os
from datetime import date
from typing import Literal

import anthropic
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import Date, cast, func, select
from starlette.concurrency import run_in_threadpool

from tori.admin import Administrator
from tori.assistant_ai import MODEL, provider
from tori.assistant_budget import reserve, settle
from tori.auth import client_address, require_origin
from tori.db import Database
from tori.rates import local_time
from tori.revenue import Period, RevenueReport, revenue_report

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/admin", dependencies=[Depends(require_origin)])

Metric = Literal["net_revenue", "gross_sales", "refunds", "order_count"]
QUERY_COST = 200  # budget cents, enough for one short request

TOOLS = [
    {
        "name": "get_revenue",
        "description": (
            "Look up a revenue metric for a date range. "
            "metric: net_revenue (sales minus refunds), gross_sales, refunds, order_count. "
            "period: 30d (last 30 days), 12w (last 12 weeks), 6m (last 6 months). "
            "Returns the number in minor currency units and the exact date range."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "metric": {
                    "type": "string",
                    "enum": ["net_revenue", "gross_sales", "refunds", "order_count"],
                },
                "period": {"type": "string", "enum": ["30d", "12w", "6m"]},
            },
            "required": ["metric", "period"],
        },
    }
]


class Query(BaseModel):
    question: str = Field(max_length=500)


class CurrencyAnswer(BaseModel):
    currency: str
    value: int
    explanation: str


class Answer(BaseModel):
    metric: str
    first_day: date
    last_day: date
    currencies: list[CurrencyAnswer]


class RevenueAnswer(BaseModel):
    understood: bool
    answer: Answer | None = None
    message: str | None = None


metric_names: dict[str, str] = {
    "net_revenue": "doanh thu thuần",
    "gross_sales": "doanh thu gộp",
    "refunds": "hoàn tiền",
    "order_count": "số đơn hàng",
}


@router.post("/revenue/ask", responses={503: {"description": "AI unavailable"}})
async def ask_revenue(
    data: Query, request: Request, db: Database, user: Administrator
) -> RevenueAnswer:
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise HTTPException(503, detail={"code": "ai_unavailable"})

    address = client_address(request)
    reservation = await run_in_threadpool(reserve, user.id, address, QUERY_COST)
    if isinstance(reservation, str):
        raise HTTPException(503, detail={"code": "ai_unavailable"})

    cost = 0
    try:
        async with provider(key) as client:
            try:
                response = await client.messages.create(
                    model=MODEL,
                    max_tokens=300,
                    system=(
                        "You are a revenue assistant for Tori, a bike shop. "
                        "The admin asks about sales. Use the get_revenue tool to look up numbers. "
                        "Pick the metric and period that best match the question. "
                        "If the question is not about revenue or sales, say you only know about revenue."
                    ),
                    tools=TOOLS,  # type: ignore[arg-type]
                    messages=[{"role": "user", "content": data.question}],
                )
                cost = response.usage.input_tokens + response.usage.output_tokens
            except anthropic.APIError:
                raise HTTPException(503, detail={"code": "ai_unavailable"})
    finally:
        settle(reservation, cost)

    # Find the tool call.
    tool_use = next(
        (block for block in response.content if block.type == "tool_use"), None
    )
    if tool_use is None:
        text = next((b.text for b in response.content if hasattr(b, "text")), "")
        return RevenueAnswer(
            understood=False, message=text or "Tôi chỉ biết về doanh thu."
        )

    args: dict[str, str] = tool_use.input if isinstance(tool_use.input, dict) else {}  # type: ignore[assignment]
    metric = args.get("metric", "")
    period_str = args.get("period", "")
    if metric not in ("net_revenue", "gross_sales", "refunds", "order_count"):
        return RevenueAnswer(understood=False, message="Tôi chỉ biết về doanh thu.")
    if period_str not in ("30d", "12w", "6m"):
        return RevenueAnswer(
            understood=False,
            message="Tôi chỉ tra được 30 ngày, 12 tuần hoặc 6 tháng gần nhất.",
        )
    period: Period = period_str  # type: ignore[assignment]

    def _query() -> RevenueReport:
        with db.begin():
            today_row = db.scalar(
                select(cast(func.timezone(local_time.key, func.now()), Date))
            )
            today = today_row if isinstance(today_row, date) else date.today()
            return revenue_report(db, today, period, demo=False)

    report = await run_in_threadpool(_query)
    name = metric_names.get(metric, metric)

    currencies: list[CurrencyAnswer] = []
    for c in report.currencies:
        values: dict[str, int] = {
            "net_revenue": c.current.net_minor,
            "gross_sales": c.current.captured_sales_minor,
            "refunds": c.current.settled_sale_refunds_minor,
            "order_count": c.current.orders,
        }
        value = values[metric]
        if metric == "order_count":
            text = f"{name}: {value} đơn"
        else:
            formatted = f"{value:,}".replace(",", ".")
            text = f"{name}: {formatted} {c.currency}"
        currencies.append(
            CurrencyAnswer(currency=c.currency, value=value, explanation=text)
        )

    return RevenueAnswer(
        understood=True,
        answer=Answer(
            metric=metric,
            first_day=report.first_day,
            last_day=report.last_day,
            currencies=currencies,
        ),
    )
