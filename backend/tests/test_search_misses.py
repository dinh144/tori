"""What customers searched for and the shop does not have: words and a day, nothing else."""

from collections.abc import Iterator
from datetime import date, datetime, timedelta
from typing import Any

import pytest
import test_checkout
from fastapi.testclient import TestClient
from sqlalchemy import delete, inspect, select
from sqlalchemy.orm import Session
from test_checkout import headers, origin, staff_login

from tori import popularity, search_misses
from tori.db import database_engine
from tori.main import app
from tori.models import Product, ProductTranslation, SearchMiss
from tori.rates import local_time

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
browser = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/143.0 Safari/537.36"
)
today = datetime.now(local_time).date()


@pytest.fixture(autouse=True)
def forget_visits() -> Iterator[None]:
    with Session(database_engine()) as db, db.begin():
        db.execute(delete(SearchMiss))
    popularity.visits.clear()
    popularity.visits_day = date.min
    yield
    popularity.visits.clear()
    popularity.visits_day = date.min


def search(q: str, address: str = "192.0.2.1", agent: str = browser) -> None:
    with TestClient(app, base_url=origin, client=(address, 5000)) as visitor:
        answer = visitor.post(
            "/api/search-misses",
            json={"q": q},
            headers={**headers, "user-agent": agent},
        )
    assert (answer.status_code, answer.content) == (204, b"")
    assert "set-cookie" not in answer.headers


def rows() -> list[tuple[date, str, str, int]]:
    with Session(database_engine()) as db:
        found = db.scalars(
            select(SearchMiss).order_by(SearchMiss.day, SearchMiss.words)
        )
        return [(row.day, row.words, row.spelling, row.times) for row in found]


def listed(admin: TestClient, days: int = 30) -> list[dict[str, Any]]:
    answer = admin.get(f"/api/admin/search-misses?days={days}")
    assert answer.status_code == 200, answer.text
    assert answer.headers["cache-control"] == "no-store"
    result: list[dict[str, Any]] = answer.json()
    return result


def test_the_table_holds_words_a_day_and_a_count_only(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    columns = inspect(database_engine()).get_columns("search_misses")
    assert {column["name"] for column in columns} == {
        "day",
        "words",
        "spelling",
        "times",
    }


def test_spellings_count_together_and_a_reload_does_not_count(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    search("  Mũ   TRẺ em! ")
    search("mu tre em")
    assert rows() == [(today, "mu tre em", "mũ trẻ em", 1)]
    search("mu tre em", address="192.0.2.2")
    assert rows() == [(today, "mu tre em", "mũ trẻ em", 2)]


def test_only_words_that_find_nothing_count(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    _, slug, _ = checkout_data
    search(slug)
    search("...")
    search("")
    search("zzqq", agent="Googlebot")
    assert rows() == []


@pytest.mark.parametrize(
    "private",
    [
        "0912 345 678",
        "0912*345*678",
        "0912|345|678",
        "an.nguyen@example.com",
        "don hang TR-1001",
        "tên tôi là Nguyễn Văn An",
        "3f2b8c1d-1111-2222-3333-444455556666",
        "nguyen van a 12 le loi quan 1 sai gon",
    ],
)
def test_private_searches_are_dropped_whole(
    checkout_data: tuple[TestClient, str, list[int]], private: str
) -> None:
    search(f"zzqq {private}")
    assert rows() == []


def test_long_text_is_refused_and_new_words_stop_at_the_daily_limit(
    checkout_data: tuple[TestClient, str, list[int]], monkeypatch: pytest.MonkeyPatch
) -> None:
    with TestClient(app, base_url=origin) as visitor:
        refused = visitor.post(
            "/api/search-misses", json={"q": "z" * 81}, headers=headers
        )
        assert refused.status_code == 422
        assert visitor.post("/api/search-misses", json={"q": "zz"}).status_code == 403
    monkeypatch.setattr(search_misses, "new_each_day", 2)
    for words in ("zza", "zzb", "zzc"):
        search(words)
    # What is already there still counts.
    search("zza", address="192.0.2.2")
    assert [(row[1], row[3]) for row in rows()] == [("zza", 2), ("zzb", 1)]
    # A flood takes no room among the visits that the page views count.
    assert len(popularity.visits) == 3


def test_staff_read_what_was_missed_twice_most_often_first(
    checkout_data: tuple[TestClient, str, list[int]],
) -> None:
    _, slug, _ = checkout_data
    with Session(database_engine()) as db, db.begin():
        for days_ago, words, spelling, times in (
            (0, "xe tandem", "xe tandem", 1),
            (40, "xe tandem", "Xe Tandem", 5),
            (3, "mu tre em", "mũ trẻ em", 1),
            (2, "mu tre em", "mu tre em", 1),
            (0, "once", "once", 1),
            (100, "long ago", "long ago", 9),
        ):
            day = today - timedelta(days=days_ago)
            db.add(SearchMiss(day=day, words=words, spelling=spelling, times=times))
    with TestClient(app, base_url=origin) as admin:
        assert admin.get("/api/admin/search-misses").status_code == 401
        staff_login(admin, None)
        assert listed(admin) == [
            {"words": "mũ trẻ em", "times": 2, "last": str(today - timedelta(days=2))}
        ]
        assert [(row["words"], row["times"]) for row in listed(admin, 90)] == [
            ("Xe Tandem", 6),
            ("mũ trẻ em", 2),
        ]
        assert admin.get("/api/admin/search-misses?days=7").status_code == 422
        # The shop has it now: a name that the words find.
        with Session(database_engine()) as db, db.begin():
            product = db.scalars(select(Product).where(Product.slug == slug)).one()
            db.add(
                ProductTranslation(
                    product_id=product.id, locale="vi", name="Mũ trẻ em", description=""
                )
            )
        assert [row["words"] for row in listed(admin, 90)] == ["Xe Tandem"]

    search_misses.drop_old_misses(database_engine())
    assert "long ago" not in [row[1] for row in rows()]
    assert len(rows()) == 5
