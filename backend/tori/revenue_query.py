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
from tori.auth import require_origin
from tori.db import Database
from tori.rates import local_time
from tori.revenue import Period, RevenueReport, revenue_report

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/admin", dependencies=[Depends(require_origin)])

Metric = Literal["net_revenue", "gross_sales", "refunds", "order_count"]


class Query(BaseModel):
    question: str = Field(max_length=500)


class Answer(BaseModel):
    metric: str
    value: int
    currency: str
    first_day: date
    last_day: date
    explanation: str


class RevenueAnswer(BaseModel):
    understood: bool
    answer: Answer | None = None
    message: str | None = None


TOOLS = [
    {
        "name": "get_revenue",
        "description": (
            "Look up a revenue metric for a date range. "
            "metric: net_revenue (sales minus refunds), gross_sales, refunds, order_count. "
            "period: 30d (last 30 days), 12w (last 12 weeks), 6m (last 6 months). "
            "Returns the number in minor currency units (VND dong) and the exact date range."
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


@router.post("/revenue/ask", responses={503: {"description": "AI unavailable"}})
async def ask_revenue(
    data: Query, request: Request, db: Database, user: Administrator
) -> RevenueAnswer:
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise HTTPException(503, detail={"code": "ai_unavailable"})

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
        except anthropic.APIError:
            raise HTTPException(503, detail={"code": "ai_unavailable"})

    # Find the tool call.
    tool_use = next(
        (block for block in response.content if block.type == "tool_use"), None
    )
    if tool_use is None:
        # Model chose not to call the tool → it doesn't understand.
        text = next((b.text for b in response.content if hasattr(b, "text")), "")
        return RevenueAnswer(
            understood=False, message=text or "Tôi chỉ biết về doanh thu."
        )

    args: dict[str, str] = tool_use.input if isinstance(tool_use.input, dict) else {}  # type: ignore[assignment]
    metric = args.get("metric", "net_revenue")
    period_str = args.get("period", "30d")
    period: Period = period_str if period_str in ("30d", "12w", "6m") else "30d"  # type: ignore[assignment]

    # Run the actual query in a thread (sync DB).
    def _query() -> tuple[date, RevenueReport]:
        with db.begin():
            today_row = db.scalar(
                select(cast(func.timezone(local_time.key, func.now()), Date))
            )
            today = today_row if isinstance(today_row, date) else date.today()
            return today, revenue_report(db, today, period, demo=False)

    _, report = await run_in_threadpool(_query)

    # Sum across currencies (the shop uses VND).
    total_net = sum(c.current.net_minor for c in report.currencies)
    total_sales = sum(c.current.captured_sales_minor for c in report.currencies)
    total_refunds = sum(c.current.settled_sale_refunds_minor for c in report.currencies)
    total_orders = sum(c.current.orders for c in report.currencies)
    currency = report.currencies[0].currency if report.currencies else "VND"

    values: dict[str, int] = {
        "net_revenue": total_net,
        "gross_sales": total_sales,
        "refunds": total_refunds,
        "order_count": total_orders,
    }
    value = values.get(metric, total_net)
    metric_names = {
        "net_revenue": "doanh thu thuần",
        "gross_sales": "doanh thu gộp",
        "refunds": "hoàn tiền",
        "order_count": "số đơn hàng",
    }
    name = metric_names.get(metric, metric)

    if metric == "order_count":
        explanation = f"{name}: {value} đơn từ {report.first_day} đến {report.last_day}"
    else:
        formatted = f"{value:,}".replace(",", ".")
        explanation = f"{name}: {formatted} {currency} từ {report.first_day} đến {report.last_day}"

    return RevenueAnswer(
        understood=True,
        answer=Answer(
            metric=metric,
            value=value,
            currency=currency,
            first_day=report.first_day,
            last_day=report.last_day,
            explanation=explanation,
        ),
    )
