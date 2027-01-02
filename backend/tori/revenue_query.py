"""Let an admin ask a revenue question in natural language.

The model picks a predefined computation and a date range; it never
writes SQL or invents numbers. The result comes from `revenue_report`.
"""

import logging
import os
import re
import unicodedata
from datetime import date
from typing import Literal
from uuid import UUID

import anthropic
from anyio import CancelScope
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from tori.admin import administrator, operator
from tori.assistant_ai import MAX_ROUND_COST, MODEL, provider, round_cost
from tori.assistant_budget import reserve, settle
from tori.auth import client_address, current_user, require_origin
from tori.db import LongDatabase
from tori.fulfilment import staff_user
from tori.revenue import Period, current_revenue_report

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/admin", dependencies=[Depends(require_origin)])

Metric = Literal["net_revenue", "gross_sales", "refunds", "order_count"]

PERIOD_WORDS: dict[Period, str] = {
    "30d": r"(?:last|past) 30 days|30 ngày (?:qua|gần nhất)",
    "12w": r"(?:last|past) 12 weeks|12 tuần (?:qua|gần nhất)",
    "6m": r"(?:last|past) 6 months|6 tháng (?:qua|gần nhất)",
}

QUESTION_WORD = re.compile(
    "what|is|was|were|the|how|much|many|did|we|have|show|me|tell|please|in|for|over|"
    "during|our|total|net|gross|revenue|sales|refunds|refunded|orders|order|count|"
    "doanh|thu|ròng|thuần|gộp|tổng|tiền|hoàn|số|đơn|hàng|bán|được|bao|nhiêu|trong|"
    "của|là|cho|xem|hãy|có|đã|tính"
)

TOOLS = [
    {
        "name": "get_revenue",
        "description": (
            "Look up a revenue metric for a date range. "
            "metric: net_revenue (sales minus refunds), gross_sales, refunds, order_count. "
            "period: 30d (last 30 days), 12w (last 12 weeks), 6m (last 6 months)."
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
    demo: bool = True


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    metric: Metric
    period: Period


class CurrencyAnswer(BaseModel):
    currency: str
    value: int


class Answer(BaseModel):
    metric: Metric
    first_day: date
    last_day: date
    currencies: list[CurrencyAnswer]


class RevenueAnswer(BaseModel):
    understood: bool
    answer: Answer | None = None


def explicit_period(question: str) -> Period | None:
    for period, phrase in PERIOD_WORDS.items():
        remaining, matches = re.subn(rf"\b(?:{phrase})\b", "", question)
        words = remaining.split()
        if (
            matches == 1
            and words
            and all(QUESTION_WORD.fullmatch(word) for word in words)
        ):
            return period
    return None


@router.post("/revenue/ask", responses={503: {"description": "AI unavailable"}})
async def ask_revenue(
    data: Query, request: Request, db: LongDatabase, http_response: Response
) -> RevenueAnswer:
    def finish_authentication() -> UUID:
        try:
            return administrator(operator(current_user(request, http_response, db))).id
        finally:
            db.rollback()

    principal = await run_in_threadpool(finish_authentication)
    question = " ".join(unicodedata.normalize("NFC", data.question).casefold().split())
    question = question.rstrip("?.!").rstrip()
    period = explicit_period(question)
    if period is None:
        return RevenueAnswer(understood=False)

    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key or not key.strip():
        raise HTTPException(503, detail={"code": "ai_unavailable"})

    address = client_address(request)
    with CancelScope(shield=True):
        reservation = await run_in_threadpool(
            reserve, principal, address, MAX_ROUND_COST, customer_assistant=False
        )
    if isinstance(reservation, str):
        raise HTTPException(503, detail={"code": "ai_unavailable"})

    cost = MAX_ROUND_COST
    try:
        async with provider(key) as client:
            response = await client.messages.create(
                model=MODEL,
                max_tokens=300,
                system=(
                    "Classify the English or Vietnamese shop revenue question. "
                    "Call get_revenue only for one requested metric and one exact supported period. "
                    "Never substitute a period or calculate figures. Do not answer in prose."
                ),
                tools=TOOLS,  # type: ignore[arg-type]
                messages=[{"role": "user", "content": question}],
            )
            cost = round_cost(response.usage)
    except anthropic.APIError as error:
        raise HTTPException(503, detail={"code": "ai_unavailable"}) from error
    finally:
        with CancelScope(shield=True):
            try:
                await run_in_threadpool(settle, reservation, cost)
            except SQLAlchemyError:
                logger.warning(
                    "Revenue question settlement failed for day %s", reservation.day
                )

    calls = [block for block in response.content if block.type == "tool_use"]
    if len(calls) != 1 or calls[0].name != "get_revenue":
        return RevenueAnswer(understood=False)
    try:
        choice = Selection.model_validate(calls[0].input)
    except ValidationError:
        return RevenueAnswer(understood=False)
    if choice.period != period:
        return RevenueAnswer(understood=False)

    def query() -> Answer:
        with db.begin():
            if staff_user(request, db, admin_only=True).id != principal:
                raise HTTPException(401, detail={"code": "session_required"})
            report = current_revenue_report(db, choice.period, data.demo)

        currencies = []
        for row in report.currencies:
            values = {
                "net_revenue": row.current.net_minor,
                "gross_sales": row.current.captured_sales_minor,
                "refunds": row.current.settled_sale_refunds_minor,
                "order_count": row.current.orders,
            }
            currencies.append(
                CurrencyAnswer(currency=row.currency, value=values[choice.metric])
            )
        return Answer(
            metric=choice.metric,
            first_day=report.first_day,
            last_day=report.last_day,
            currencies=currencies,
        )

    return RevenueAnswer(understood=True, answer=await run_in_threadpool(query))
