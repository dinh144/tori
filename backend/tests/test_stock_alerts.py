from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4

import pytest
import test_checkout
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session
from test_account_deletion import traces
from test_cash import sign_in
from test_checkout import headers, origin, staff_login

from tori.account_mail import (
    FakeMailtrap,
    MailMessage,
    MailRejected,
    deliver_mail,
    queue_stock_mail,
    stock_mail_kind,
)
from tori.auth import account_attempts
from tori.db import database_engine
from tori.main import app
from tori.models import (
    Inventory,
    LoginLimit,
    OutboxJob,
    Product,
    ProductTranslation,
    StockAlert,
    Variant,
)
from tori.stock_alerts import max_alerts

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
type Shop = tuple[TestClient, str, list[int]]


@pytest.fixture(autouse=True)
def quiet_queue(checkout_data: Shop) -> None:
    """Only the mail of the test itself is due, and every version starts sold out."""
    with Session(database_engine()) as db, db.begin():
        db.execute(delete(StockAlert))
        db.execute(update(OutboxJob).values(status="done"))
        db.execute(delete(LoginLimit))
        product_id = db.scalars(
            select(Variant.product_id).where(Variant.sku == checkout_data[1])
        ).one()
        db.add_all(
            ProductTranslation(
                product_id=product_id, locale=locale, name=name, description="-"
            )
            for locale, name in (("vi", "Xe Gió"), ("en", "Wind Bike"))
        )
    stock(checkout_data[1], 0)


def visitor() -> TestClient:
    return TestClient(app, base_url=origin, client=(uuid4().hex, 5000), headers=headers)


def stock(sku: str, on_hand: int, held: int = 0) -> None:
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(Inventory)
            .where(
                Inventory.variant_id.in_(
                    select(Variant.id).where(Variant.sku == sku).scalar_subquery()
                )
            )
            .values(on_hand=on_hand, held=held)
        )


def ask(client: TestClient, sku: str, locale: str = "vi") -> None:
    answer = client.post("/api/me/stock-alerts", json={"sku": sku, "locale": locale})
    assert answer.status_code == 204, answer.text


def run_worker() -> list[MailMessage]:
    """What `run_mail_worker` does until nothing is left."""
    mail = FakeMailtrap()
    while deliver_mail(database_engine(), mail) or queue_stock_mail(database_engine()):
        pass
    return mail.messages


def open_alerts() -> int:
    with Session(database_engine()) as db:
        return db.scalars(select(func.count()).select_from(StockAlert)).one()


def ask_as_guest(client: TestClient, sku: str, email: str) -> None:
    answer = client.post("/api/stock-alerts", json={"sku": sku, "email": email})
    assert (answer.status_code, answer.json()) == (202, {"accepted": True})


def link_token(messages: list[MailMessage]) -> str:
    (message,) = messages
    path, token = message.link.split("#token=")
    assert path == f"{origin}/account/stock-alert"
    return token


def test_one_click_then_exactly_one_mail(checkout_data: Shop) -> None:
    _, sku, _ = checkout_data
    buyer = visitor()
    email = sign_in(buyer)
    assert buyer.get("/api/me/stock-alerts").json() == []
    ask(buyer, sku)
    ask(buyer, sku, "en")
    (listed,) = buyer.get("/api/me/stock-alerts").json()
    assert {**listed, "id": ""} == {
        "id": "",
        "sku": sku,
        "name_vi": "Xe Gió",
        "name_en": "Wind Bike",
        "options": {"size": "M", "finish": "black"},
        "path": f"/bikes/{sku}?sku={sku}",
    }
    assert run_worker() == []

    stock(sku, 1)
    (message,) = run_worker()
    assert message.recipient == email
    assert message.link == f"{origin}/bikes/{sku}?sku={sku}"
    assert message.subject == "Đã có hàng lại: Xe Gió"
    assert "Xe Gió (M, black)" in message.body
    assert "không giữ hàng" in message.body
    assert buyer.get("/api/me/stock-alerts").json() == []

    stock(sku, 0)
    stock(sku, 1)
    assert run_worker() == []


def test_the_mail_speaks_the_language_of_the_page(checkout_data: Shop) -> None:
    buyer = visitor()
    sign_in(buyer)
    ask(buyer, checkout_data[1], "en")
    stock(checkout_data[1], 1)
    (message,) = run_worker()
    assert message.subject == "Back in stock: Wind Bike"
    assert "not reserved" in message.body


def test_goods_all_held_by_orders_are_not_back(checkout_data: Shop) -> None:
    buyer = visitor()
    sign_in(buyer)
    ask(buyer, checkout_data[1])
    stock(checkout_data[1], 1, held=1)
    assert run_worker() == []
    # What an expired or cancelled order does.
    stock(checkout_data[1], 1, held=0)
    assert len(run_worker()) == 1


def test_gone_again_before_the_mail_is_built_waits_for_the_next_time(
    checkout_data: Shop,
) -> None:
    _, sku, _ = checkout_data
    buyer = visitor()
    sign_in(buyer)
    ask(buyer, sku)
    stock(sku, 1)
    assert queue_stock_mail(database_engine())
    stock(sku, 0)
    assert run_worker() == []
    assert len(buyer.get("/api/me/stock-alerts").json()) == 1
    stock(sku, 1)
    assert len(run_worker()) == 1


@pytest.mark.parametrize("hidden", ["product", "variant"])
def test_nothing_is_said_about_hidden_goods(checkout_data: Shop, hidden: str) -> None:
    _, sku, _ = checkout_data
    buyer = visitor()
    sign_in(buyer)
    ask(buyer, sku)
    stock(sku, 1)
    assert queue_stock_mail(database_engine())
    with Session(database_engine()) as db, db.begin():
        if hidden == "product":
            db.execute(
                update(Product).where(Product.slug == sku).values(lifecycle="archived")
            )
        else:
            db.execute(update(Variant).where(Variant.sku == sku).values(archived=True))
    assert run_worker() == []
    assert buyer.get("/api/me/stock-alerts").json()[0]["path"] is None
    refused = buyer.post("/api/me/stock-alerts", json={"sku": sku, "locale": "vi"})
    assert refused.status_code == 404


def test_goods_in_stock_need_no_request(checkout_data: Shop) -> None:
    _, sku, _ = checkout_data
    stock(sku, 1)
    buyer, guest = visitor(), visitor()
    sign_in(buyer)
    body = {"sku": sku, "locale": "vi"}
    for answer in (
        buyer.post("/api/me/stock-alerts", json=body),
        guest.post("/api/stock-alerts", json={"sku": sku, "email": "a@example.test"}),
    ):
        assert answer.status_code == 409
        assert answer.json()["detail"]["code"] == "in_stock"


def test_two_workers_send_one_mail_per_person(checkout_data: Shop) -> None:
    _, sku, _ = checkout_data
    waiting = set()
    for _ in range(6):
        buyer = visitor()
        waiting.add(sign_in(buyer))
        ask(buyer, sku)
    stock(sku, 1)
    with ThreadPoolExecutor(4) as pool:
        sent = [
            message
            for part in pool.map(lambda _: run_worker(), range(4))
            for message in part
        ]
    assert sorted(message.recipient for message in sent) == sorted(waiting)
    assert open_alerts() == 0


def test_a_refused_mail_closes_the_request(checkout_data: Shop) -> None:
    class Refusing:
        def send(self, message: MailMessage) -> None:
            raise MailRejected

    buyer = visitor()
    sign_in(buyer)
    ask(buyer, checkout_data[1])
    stock(checkout_data[1], 1)
    assert queue_stock_mail(database_engine())
    assert deliver_mail(database_engine(), Refusing())
    assert open_alerts() == 0
    assert run_worker() == []


def test_a_mail_that_did_not_leave_is_sent_later(checkout_data: Shop) -> None:
    class Broken:
        def send(self, message: MailMessage) -> None:
            raise OSError

    buyer = visitor()
    sign_in(buyer)
    ask(buyer, checkout_data[1])
    stock(checkout_data[1], 1)
    assert queue_stock_mail(database_engine())
    assert deliver_mail(database_engine(), Broken())
    assert not queue_stock_mail(database_engine())
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(OutboxJob)
            .where(OutboxJob.status == "pending")
            .values(next_run_at=func.clock_timestamp())
        )
    assert len(run_worker()) == 1


def test_other_mail_goes_first_and_the_inbox_cap_spreads_the_rest(
    checkout_data: Shop,
) -> None:
    _, sku, _ = checkout_data
    buyer = visitor()
    email = sign_in(buyer)
    ask(buyer, sku)
    with Session(database_engine()) as db, db.begin():
        first = db.scalars(select(Variant).where(Variant.sku == sku)).one()
        for size in ("S", "L", "XL"):
            variant = Variant(
                product_id=first.product_id,
                bike_id=first.bike_id,
                sku=f"{sku}-{size}",
                size=size,
                finish="black",
                options={"size": size, "finish": "black"},
            )
            db.add(variant)
            db.flush()
            db.add(StockAlert(email=email, variant_id=variant.id, locale="vi"))
            db.add(
                Inventory(
                    store_id=checkout_data[2][0], variant_id=variant.id, on_hand=1
                )
            )
    stock(sku, 1)
    assert queue_stock_mail(database_engine())
    assert visitor().post("/api/auth/email/signup", json={"email": "n@example.test"})
    sent = run_worker()
    assert [message.purpose for message in sent] == ["verify", *[stock_mail_kind] * 3]
    assert open_alerts() == 1
    with Session(database_engine()) as db, db.begin():
        db.execute(delete(LoginLimit))
        db.execute(
            update(StockAlert).values(
                wait_until=StockAlert.wait_until - timedelta(minutes=30)
            )
        )
    assert len(run_worker()) == 1


def test_a_guest_confirms_before_anything_else_is_sent(checkout_data: Shop) -> None:
    _, sku, _ = checkout_data
    guest, email = visitor(), f"{uuid4().hex}@example.test"
    ask_as_guest(guest, sku, f" {email.upper()} ")
    first = run_worker()
    token = link_token(first)
    assert first[0].recipient == email
    assert sku not in first[0].body
    stock(sku, 1)
    assert run_worker() == []
    stock(sku, 0)

    confirmed = guest.post(
        "/api/stock-alerts/confirm", json={"token": token, "locale": "en"}
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["path"] == f"/bikes/{sku}?sku={sku}"
    used = guest.post(
        "/api/stock-alerts/confirm", json={"token": token, "locale": "en"}
    )
    assert used.status_code == 400
    stock(sku, 1)
    (message,) = run_worker()
    assert (message.recipient, message.purpose) == (email, stock_mail_kind)
    assert message.subject == "Back in stock: Wind Bike"


def test_guest_and_account_of_one_address_are_one_person(checkout_data: Shop) -> None:
    _, sku, _ = checkout_data
    buyer = visitor()
    email = sign_in(buyer)
    ask(buyer, sku)
    ask_as_guest(visitor(), sku, email)
    token = link_token(run_worker())
    assert (
        visitor()
        .post("/api/stock-alerts/confirm", json={"token": token, "locale": "en"})
        .is_success
    )
    assert open_alerts() == 1


def test_guest_requests_keep_to_the_existing_limits(checkout_data: Shop) -> None:
    guest, email = visitor(), f"{uuid4().hex}@example.test"
    body = {"sku": checkout_data[1], "email": email}
    codes = [
        guest.post("/api/stock-alerts", json=body).status_code
        for _ in range(2 * account_attempts + 1)
    ]
    # Over the turn of a minute, one of the two minutes still has too many.
    assert codes[0] == 202 and 429 in codes
    assert len(run_worker()) == 3
    for wrong in ({"email": "nobody"}, {"sku": "a\x00b"}):
        answer = visitor().post("/api/stock-alerts", json={**body, **wrong})
        assert answer.status_code == 422, wrong


def test_only_the_customer_sees_and_cancels_their_requests(
    checkout_data: Shop,
) -> None:
    _, sku, stores = checkout_data
    buyer, other, guest, staff = visitor(), visitor(), visitor(), visitor()
    sign_in(buyer)
    sign_in(other)
    staff_login(staff, stores[0])
    ask(buyer, sku)
    alert = buyer.get("/api/me/stock-alerts").json()[0]["id"]
    assert other.get("/api/me/stock-alerts").json() == []
    assert guest.get("/api/me/stock-alerts").json() is None
    assert staff.get("/api/me/stock-alerts").json() is None
    for client in (guest, staff):
        refused = client.post("/api/me/stock-alerts", json={"sku": sku, "locale": "vi"})
        assert refused.status_code == 401
        assert client.delete(f"/api/me/stock-alerts/{alert}").status_code == 401
    # The answer to a stranger is that to somebody who has none.
    assert other.delete(f"/api/me/stock-alerts/{alert}").status_code == 204
    assert open_alerts() == 1
    stock(sku, 1)
    assert queue_stock_mail(database_engine())
    assert buyer.delete(f"/api/me/stock-alerts/{alert}").status_code == 204
    assert run_worker() == []


def test_an_unproven_account_address_gets_no_request(checkout_data: Shop) -> None:
    buyer = visitor()
    sign_in(buyer, verified=False)
    assert buyer.get("/api/me/stock-alerts").json() is None
    refused = buyer.post(
        "/api/me/stock-alerts", json={"sku": checkout_data[1], "locale": "vi"}
    )
    assert refused.status_code == 403
    assert refused.json()["detail"]["code"] == "email_unverified"


def test_open_requests_have_a_limit(
    checkout_data: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert max_alerts == 20
    monkeypatch.setattr("tori.stock_alerts.max_alerts", 0)
    buyer = visitor()
    sign_in(buyer)
    refused = buyer.post(
        "/api/me/stock-alerts", json={"sku": checkout_data[1], "locale": "vi"}
    )
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "stock_alert_limit"


def test_export_and_deletion_cover_the_requests(checkout_data: Shop) -> None:
    _, sku, _ = checkout_data
    buyer, admin = visitor(), visitor()
    email = sign_in(buyer)
    staff_login(admin, None)
    ask(buyer, sku)
    exported = buyer.post("/api/me/export")
    assert exported.status_code == 200, exported.text
    (row,) = exported.json()["stock_alerts"]
    assert (row["sku"], row["name"]) == (sku, "Xe Gió")
    assert buyer.post("/api/me/deletion").status_code == 200
    request_id = next(
        item["id"]
        for item in admin.get("/api/admin/account-deletions").json()
        if item["email"] == email
    )
    done = admin.post(f"/api/admin/account-deletions/{request_id}/confirm")
    assert done.status_code == 204, done.text
    assert open_alerts() == 0
    assert traces(email) == set()
