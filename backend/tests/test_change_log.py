"""The change log says what was changed, from which value to which value, and why."""

import ast
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, get_args
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session
from test_admin import origin, pytestmark, sign_in, workspace

from tori.admin_audit import AuditAction, AuditField, changed
from tori.auth import passwords
from tori.db import database_engine
from tori.main import app
from tori.models import (
    AdminAuditEvent,
    DeskRoleChange,
    Inventory,
    Store,
    User,
    Variant,
    removed,
)

__all__ = ["pytestmark", "workspace"]
Workspace = tuple[str, str, str]
headers = {"Origin": origin}
# Kinds that only happen: there is no value before or after them.
without_values = {
    "account.delete",
    "launch.photo",
    "mail.retry",
    "staff.two_step_reset",
    "support.claim",
    "support.release",
    "support.reply",
    "trip.start",
    # `details` already holds the amounts.
    "trade_in.decline",
    "trade_in.quote",
    # A sentence that names the goods says it all: their price stays.
    "price.dismiss",
}


def writes() -> list[tuple[str, ast.Call]]:
    source = Path(__file__).parents[1] / "tori"
    return [
        (f"{path.name}:{node.lineno}", node)
        for path in sorted(source.glob("*.py"))
        for node in ast.walk(ast.parse(path.read_text()))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "audit_change"
    ]


def test_every_write_keeps_the_values() -> None:
    calls = writes()
    assert len(calls) >= 50
    missing = []
    for place, call in calls:
        named = {
            str(node.value)
            for node in ast.walk(call.args[2])
            if isinstance(node, ast.Constant) and "." in str(node.value)
        }
        if "changes" not in {word.arg for word in call.keywords} and not (
            named and named <= without_values
        ):
            missing.append(place)
    assert missing == []


def test_long_texts_are_shortened_around_the_difference() -> None:
    start = "a" * 300
    before, after = f"{start}old{'z' * 300}", f"{start}new{'z' * 300}"
    [old, new] = changed({"body_vi": before}, {"body_vi": after})["body_vi"]
    assert "old" in old and "new" in new
    assert len(old) <= 122 and old[0] == old[-1] == "…"
    assert changed(
        {"minutes": 30, "active": True}, {"minutes": 45, "active": True}
    ) == {"minutes": [30, 45]}
    # A new row has no value before it.
    created: dict[AuditField, Any] = {"minutes": 45, "ends_at": None, "title_en": ""}
    assert changed(None, created) == {"minutes": [45]}


def admin(unique: str) -> TestClient:
    """An account of its own: rules and movements keep naming who wrote them."""
    client = TestClient(app, base_url=origin, client=(unique, 5000), headers=headers)
    with Session(database_engine()) as db, db.begin():
        db.add(
            User(
                email=f"log-{unique}-admin@example.test",
                password_hash=passwords.hash("test-password"),
                role="admin",
            )
        )
    sign_in(client, f"log-{unique}", "admin")
    return client


def last(client: TestClient, action: str) -> dict[str, Any]:
    listed = client.get("/api/admin/audit", params={"action": action, "limit": 1})
    assert listed.status_code == 200, listed.text
    entry: dict[str, Any] = listed.json()["entries"][0]
    return entry


def test_product_and_category_changes_are_told_with_names(workspace: Workspace) -> None:
    unique, path, _ = workspace
    client = admin(unique)
    code = f"family-{unique}"
    family = {"name_vi": "Gia đình", "name_en": "Family"}
    client.post("/api/admin/categories", json={"code": code, **family})
    made = last(client, "category.create")
    assert made["target"] == {"vi": "Gia đình", "en": "Family"}

    first = {"name": "Xe cũ", "description": "Mô tả"}
    first_en = {"name": "Old bike", "description": "Text"}
    edit = {"revision": 1, "vi": first, "en": first_en}
    assert client.patch(path, json=edit).status_code == 200
    edit = {
        "revision": 2,
        "vi": {**first, "name": "Xe mới"},
        "en": first_en,
        "category": code,
        "lifecycle": "archived",
    }
    assert client.patch(path, json=edit).status_code == 200
    entry = last(client, "product.edit")
    assert entry["target"] == {"vi": "Xe cũ", "en": "Old bike"}
    assert entry["changes"] == {
        "name_vi": ["Xe cũ", "Xe mới"],
        "category": [
            {"vi": "Trẻ em", "en": "Kids"},
            {"vi": "Gia đình", "en": "Family"},
        ],
        "lifecycle": ["draft", "archived"],
    }

    renamed = {"name_vi": "Cả nhà", "name_en": "Family"}
    client.patch(f"/api/admin/categories/{code}", json=renamed)
    entry = last(client, "category.rename")
    assert entry["changes"] == {"name_vi": ["Gia đình", "Cả nhà"]}
    # The name of that time stays, whatever the category is called now.
    assert last(client, "category.create")["target"]["vi"] == "Gia đình"
    client.post(f"/api/admin/categories/{code}/retire")
    assert last(client, "category.retire")["changes"] == {"retired": [False, True]}


def test_stock_and_role_changes_say_why(workspace: Workspace) -> None:
    unique, _, slug = workspace
    client = admin(unique)
    with Session(database_engine()) as db:
        store = db.scalars(select(Store).where(Store.code == "hanoi")).one()
        row = db.scalars(
            select(Inventory)
            .join(Variant, Variant.id == Inventory.variant_id)
            .where(Variant.sku == slug, Inventory.store_id == store.id)
        ).one()
        lot, revision = row.lot, row.revision
        store_id, hanoi = store.id, {"vi": store.name_vi, "en": store.name_en}
        person = db.scalar(
            select(User.id).where(User.email == f"{unique}-customer@example.test")
        )
    counted = client.post(
        f"/api/admin/stock/{store_id}",
        json={
            "sku": slug,
            "lot": lot,
            "action": "adjust",
            "delta": -2,
            "revision": revision,
            "reason": "Counted again",
        },
    )
    assert counted.status_code == 200, counted.text
    entry = last(client, "stock.adjust")
    assert slug in entry["target"]["vi"]
    assert entry["changes"] == {"on_hand": [17, 15], "lot": [lot]}
    assert (entry["store_id"], entry["reason"]) == (store_id, "Counted again")

    hired = client.put(
        f"/api/admin/users/{person}/role",
        json={
            "role": "staff",
            "store_id": store_id,
            "previous_role": "customer",
            "reason": f"Hired {unique}",
        },
    )
    assert hired.status_code == 200, hired.text
    entry = last(client, "role.change")
    assert entry["person_email"] == f"{unique}-customer@example.test"
    assert entry["changes"] == {
        "role": ["customer", "staff"],
        "store": [None, hanoi],
    }
    assert entry["reason"] == f"Hired {unique}"
    with Session(database_engine()) as db, db.begin():
        # The log itself holds neither the address nor the words, so a deletion that
        # clears the account and its role changes clears them here too.
        stored = db.scalar(
            text("SELECT e::text FROM admin_audit_events e WHERE id = :id"),
            {"id": entry["id"]},
        )
        assert stored is not None and unique not in stored
        db.execute(
            update(DeskRoleChange)
            .where(DeskRoleChange.user_id == person)
            .values(reason=removed)
        )
        db.execute(
            update(User)
            .where(User.id == person)
            .values(email=f"deleted-{person}@deleted.invalid")
        )
    entry = last(client, "role.change")
    assert unique not in str({**entry, "actor_email": None})
    assert entry["reason"] == removed
    with Session(database_engine()) as db, db.begin():
        # The fixture removes its accounts and variants by these.
        db.execute(
            text("DELETE FROM desk_role_changes WHERE user_id = :id"), {"id": person}
        )
        db.execute(
            text(
                "DELETE FROM desk_stock_movements WHERE variant_id = "
                "(SELECT id FROM variants WHERE sku = :sku)"
            ),
            {"sku": slug},
        )
        db.execute(
            update(User)
            .where(User.id == person)
            .values(email=f"{unique}-customer@example.test")
        )


def test_entries_from_before_have_no_values(workspace: Workspace) -> None:
    unique, _, _ = workspace
    client = admin(unique)
    with Session(database_engine()) as db, db.begin():
        db.add(AdminAuditEvent(actor_id=uuid4(), action="discount.policy"))
        db.add(
            AdminAuditEvent(
                actor_id=uuid4(), action="discount.code", reason_ref="future:1"
            )
        )
    for action in ("discount.policy", "discount.code"):
        entry = last(client, action)
        assert (entry["target"], entry["changes"], entry["reason"]) == (None,) * 3


def test_paging_with_filters_shows_every_entry_once(workspace: Workspace) -> None:
    unique, _, _ = workspace
    client = admin(unique)
    actor = uuid4()

    def add(count: int, *, action: str = "stock.adjust", day: int = 2) -> None:
        with Session(database_engine()) as db, db.begin():
            db.add_all(
                AdminAuditEvent(
                    actor_id=actor,
                    action=action,
                    # One moment for all: only the number tells them apart.
                    occurred_at=datetime(2026, 1, day, tzinfo=UTC),
                    changes={},
                )
                for _ in range(count)
            )

    def ids(**where: str) -> set[int]:
        query = select(AdminAuditEvent.id).filter_by(actor_id=actor, **where)
        with Session(database_engine()) as db:
            return set(db.scalars(query))

    add(7)
    add(2, action="role.change")
    add(3, day=5)
    expected = ids(action="stock.adjust")
    seen: list[int] = []
    params: dict[str, Any] = {
        "actor_id": str(actor),
        "action": "stock.adjust",
        "since": "2026-01-01T00:00:00Z",
        "until": "2026-01-06T00:00:00Z",
        "limit": 3,
    }
    while True:
        page = client.get("/api/admin/audit", params=params).json()
        seen += [entry["id"] for entry in page["entries"]]
        add(1)  # Newer entries push nothing out of the pages still to come.
        if page["next_before"] is None:
            break
        params["before"] = page["next_before"]
    assert len(seen) == len(set(seen)) == 10
    assert set(seen) == expected


def test_staff_and_customers_read_nothing(workspace: Workspace) -> None:
    unique, _, _ = workspace
    for role in ("staff", "customer"):
        client = TestClient(app, base_url=origin, client=(unique, 5000))
        sign_in(client, unique, role)
        refused = client.get("/api/admin/audit")
        assert refused.status_code == 403
        assert "entries" not in refused.json()


def test_settings_keep_the_value_before_and_after(workspace: Workspace) -> None:
    unique, _, _ = workspace
    client = admin(unique)

    def put(path: str, body: dict[str, Any], method: str = "PUT") -> Any:
        answer = client.request(method, f"/api{path}", json=body)
        assert answer.status_code < 300, answer.text
        return answer.json() if answer.content else None

    policy = client.get("/api/admin/discount-policy").json()
    other = 1500 if policy["cap_bps"] != 1500 else 1600
    saved = put("/admin/discount-policy", {**policy, "cap_bps": other})
    assert last(client, "discount.policy")["changes"] == {
        "cap_bps": [policy["cap_bps"], other]
    }
    put("/admin/discount-policy", {**saved, "cap_bps": policy["cap_bps"]})

    code = f"T{unique[:12].upper()}"
    terms = {
        "kind": "percent",
        "value": 1000,
        "revision": 0,
        "stackable": False,
        "active": True,
        "starts_at": "2030-01-01T00:00:00+07:00",
    }
    put(f"/admin/discount-codes/{code}", terms)
    entry = last(client, "discount.code")
    assert entry["target"] == {"vi": code, "en": code}
    assert entry["changes"]["percent_bps"] == [1000]
    put(
        f"/admin/discount-codes/{code}",
        {**terms, "kind": "fixed", "value": 50_000, "revision": 1},
    )
    assert last(client, "discount.code")["changes"] == {
        "percent_bps": [1000, None],
        "fixed_vnd": [None, 50_000],
    }

    service = {
        "name_vi": "Rửa xe",
        "name_en": "Wash",
        "minutes": 30,
        "price_vnd": 90_000,
        "revision": 0,
    }
    put(f"/admin/services/wash-{unique}", service)
    assert last(client, "service.create")["changes"]["price_vnd"] == [90_000]
    put(
        f"/admin/services/wash-{unique}",
        {**service, "price_vnd": 120_000, "active": False, "revision": 1},
    )
    entry = last(client, "service.edit")
    assert entry["target"] == {"vi": "Rửa xe", "en": "Wash"}
    assert entry["changes"] == {"price_vnd": [90_000, 120_000], "active": [True, False]}

    zone = f"/admin/zones/z{unique}"
    town = {"name_vi": "Thị trấn", "name_en": "Town", "active": True, "revision": 0}
    put(zone, town)
    put(zone, {**town, "active": False, "revision": 1})
    entry = last(client, "delivery.coverage")
    assert entry["target"] == {"vi": "Thị trấn", "en": "Town"}
    assert entry["changes"] == {"active": [True, False]}
    with Session(database_engine()) as db:
        store = db.scalar(select(func.min(Store.id)))
    route = {"lead_days": 2, "service_days": [1, 3], "active": True, "revision": 0}
    put(f"{zone}/{store}", route)
    put(f"{zone}/{store}", {**route, "lead_days": 4, "revision": 1})
    entry = last(client, "delivery.coverage")
    assert (entry["store_id"], entry["changes"]) == (store, {"lead_days": [2, 4]})
    band = f"{zone}/weight-bands/5000"
    put(band, {"fee_vnd": 30_000, "revision": 0})
    put(band, {"fee_vnd": 35_000, "revision": 1})
    assert last(client, "delivery.fee")["changes"] == {
        "fee_vnd": [30_000, 35_000],
        "max_weight_grams": [5000],
    }
    put(band, {"fee_vnd": 35_000, "revision": 2, "new_max_weight_grams": 6000})
    assert last(client, "delivery.fee")["changes"] == {"max_weight_grams": [5000, 6000]}
    client.delete(f"/api{zone}/weight-bands/6000", params={"revision": 3})
    assert last(client, "delivery.fee_remove")["changes"] == {
        "fee_vnd": [35_000, None],
        "max_weight_grams": [6000],
    }

    start = datetime(2031, 1, 1, 2, tzinfo=UTC)
    slot = {
        "store_id": store,
        "starts_at": start.isoformat(),
        "ends_at": (start + timedelta(hours=1)).isoformat(),
        "capacity": 2,
    }
    made = put("/admin/pickup-slots", slot, "POST")
    put(
        f"/admin/pickup-slots/{made['id']}",
        {**slot, "capacity": 5, "closed": True, "revision": 1},
    )
    entry = last(client, "pickup.slot")
    assert entry["store_id"] == store
    assert entry["changes"]["capacity"] == [2, 5]
    assert entry["changes"]["closed"] == [False, True]
    assert datetime.fromisoformat(entry["changes"]["starts_at"][0]) == start

    day = f"/admin/workshop/days/{store}/2031-02-03"
    with Session(database_engine()) as db, db.begin():
        db.execute(text("DELETE FROM workshop_days WHERE day = '2031-02-03'"))
    put(day, {"revision": 0, "intervals": [[480, 720]]})
    put(day, {"revision": 1, "intervals": [[480, 720], [780, 1020]]})
    entry = last(client, "workshop.day")
    assert entry["changes"] == {
        "day": ["2031-02-03"],
        "intervals": [["08:00–12:00"], ["08:00–12:00", "13:00–17:00"]],
    }

    limits = client.get("/api/admin/assistant").json()
    put("/admin/assistant", {"daily_nanodollars": 7_000_000_000}, "PATCH")
    put("/admin/assistant", {"daily_nanodollars": 8_000_000_000}, "PATCH")
    assert last(client, "assistant.setting")["changes"] == {
        "daily_nanodollars": [7_000_000_000, 8_000_000_000]
    }
    put("/admin/assistant", {"daily_nanodollars": limits["daily_nanodollars"]}, "PATCH")

    hours = client.get("/api/support/hours").json()
    week = [{"start": "08:00", "end": "17:00"}, *[None] * 6]
    hours = put("/support/hours", {**hours, "week": week, "holidays": {}})
    week = [{"start": "09:00", "end": "17:00"}, *[None] * 6]
    holidays = {"2031-01-01": None}
    put("/support/hours", {**hours, "week": week, "holidays": holidays})
    entry = last(client, "support.hours")
    assert entry["changes"]["monday"] == ["08:00–17:00", "09:00–17:00"]
    assert "tuesday" not in entry["changes"]
    assert entry["changes"]["holidays"] == [{}, {"2031-01-01": None}]

    rules = client.get("/api/admin/reward-rules").json()
    revision = rules[0]["revision"] if rules else 0
    terms = {
        "earn_vnd": 10_000,
        "redeem_vnd": 100,
        "min_points": 10,
        "max_percent": 20,
        "max_vnd": 200_000,
        "expires_days": 365,
    }
    put("/admin/reward-rules", {**terms, "revision": revision}, "POST")
    put(
        "/admin/reward-rules",
        {**terms, "max_percent": 25, "revision": revision + 1},
        "POST",
    )
    assert last(client, "reward.rule")["changes"] == {"max_percent": [20, 25]}
    # The rule from before counts again; without one, a rule that gives nothing.
    put(
        "/admin/reward-rules",
        {**(rules[0] if rules else {}), "revision": revision + 2},
        "POST",
    )

    copy = {"title": "Bài", "description": "Tóm tắt", "body": "Nội dung"}
    english = {"title": "Post", "description": "Summary", "body": "Body"}
    slug = f"p-{unique}"
    put("/admin/journal/posts", {"slug": slug, "vi": copy, "en": english}, "POST")
    put(
        f"/admin/journal/posts/{slug}",
        {"vi": {**copy, "body": "Nội dung mới"}, "en": english, "revision": 1},
    )
    entry = last(client, "journal.update")
    assert entry["target"] == {"vi": "Bài", "en": "Post"}
    assert entry["changes"] == {"body_vi": ["Nội dung", "Nội dung mới"]}
    put(f"/admin/journal/posts/{slug}/publish", {"revision": 2}, "POST")
    assert last(client, "journal.publish")["changes"] == {
        "state": ["draft", "published"]
    }
    put(f"/admin/journal/posts/{slug}/archive", {"revision": 3}, "POST")

    item = {
        "name_vi": "Xe thử",
        "name_en": "Trial bike",
        "intro_vi": "Giới thiệu",
        "intro_en": "Intro",
    }
    voting = put("/admin/launch/items", item, "POST")["id"]
    put(f"/admin/launch/items/{voting}/open", {}, "POST")
    assert last(client, "launch.open")["target"] == {"vi": "Xe thử", "en": "Trial bike"}
    put(
        f"/admin/launch/items/{voting}/close",
        {"outcome": "declined", "reason_vi": "Đắt", "reason_en": "Too dear"},
        "POST",
    )
    assert last(client, "launch.close")["changes"] == {
        "outcome": ["declined"],
        "reason": [{"vi": "Đắt", "en": "Too dear"}],
    }


def test_every_stored_field_and_kind_is_declared() -> None:
    assert len(set(get_args(AuditAction))) == len(get_args(AuditAction))
    with Session(database_engine()) as db:
        fields = db.scalars(
            text(
                "SELECT DISTINCT jsonb_object_keys(changes) FROM admin_audit_events "
                "WHERE changes IS NOT NULL"
            )
        )
        assert set(fields) <= set(get_args(AuditField))


def test_an_entry_of_an_order_names_it(workspace: Workspace) -> None:
    unique, _, _ = workspace
    client = admin(unique)
    order = uuid4()
    with Session(database_engine()) as db, db.begin():
        db.add(
            AdminAuditEvent(
                actor_id=uuid4(), action="order.ready", subject_id=str(order)
            )
        )
        db.add(
            AdminAuditEvent(
                actor_id=uuid4(),
                action="shipment.dispatch",
                subject_id=str(uuid4()),
                order_id=order,
                changes={},
            )
        )
    for action in ("order.ready", "shipment.dispatch"):
        assert UUID(last(client, action)["order_id"]) == order
