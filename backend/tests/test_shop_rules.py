import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from tori.checkout import deposit_hold
from tori.discounts import charge_maximum, deposit_for
from tori.rates import return_cutoff
from tori.trade_in_credit import quote_validity


def test_the_questions_page_names_the_rules_of_the_server() -> None:
    source = Path(__file__).parents[2] / "frontend" / "src" / "shop-rules.json"
    rules = json.loads(source.read_text())
    received = datetime(2026, 12, 1, 3, tzinfo=UTC)  # 10:00 in Vietnam.
    last_day = return_cutoff(received) - timedelta(seconds=1)
    assert rules == {
        "card_maximum_vnd": charge_maximum,
        "deposit_percent": deposit_for(100_000_000) * 100 // 100_000_000,
        "deposit_hold_days": deposit_hold.days,
        "change_of_mind_days": (last_day.date() - received.date()).days,
        "trade_in_days": quote_validity.days,
        # test_cash.py holds the server to it: cash_refusal in checkout.py.
        "cash_delivery_below_vnd": 1_000_000,
    }
