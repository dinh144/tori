import re
from concurrent.futures import Future, ThreadPoolExecutor, wait
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
import test_checkout
from fastapi.testclient import TestClient
from sqlalchemy import delete, event, func, select, text, update
from sqlalchemy.orm import Session
from test_account_deletion import traces
from test_cash import sign_in
from test_checkout import headers, origin, staff_login

from tori import stock_alerts
from tori.account_mail import (
    FakeMailtrap,
    MailMessage,
    MailRejected,
    MailThrottled,
    MailUnavailable,
    deliver_mail,
    max_mail_attempts,
    queue_stock_mail,
    stock_mail_kind,
)
from tori.auth import account_attempts
from tori.db import database_engine
from tori.main import app
from tori.models import (
    Inventory,
    LoginLimit,
    MailProof,
    OutboxJob,
    Product,
    ProductTranslation,
    StockAlert,
    User,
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
        db.execute(delete(MailProof).where(MailProof.purpose == "stock_alert"))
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


def more_versions(shop: Shop) -> list[str]:
    """Three more sold-out versions of the bike."""
    _, sku, stores = shop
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
                price_vnd=first.price_vnd,
            )
            db.add(variant)
            db.flush()
            db.add(Inventory(store_id=stores[0], variant_id=variant.id, on_hand=0))
    return [f"{sku}-{size}" for size in ("S", "L", "XL")]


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


def confirm(token: str) -> int:
    body = {"token": token, "locale": "vi"}
    return visitor().post("/api/stock-alerts/confirm", json=body).status_code


def proofs() -> int:
    with Session(database_engine()) as db:
        return db.scalars(
            select(func.count()).where(MailProof.purpose == "stock_alert")
        ).one()


def due_again() -> None:
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(OutboxJob)
            .where(OutboxJob.status == "pending")
            .values(next_run_at=func.clock_timestamp())
        )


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
    assert message.subject == "Đã có hàng lại · Xe Gió"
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
    assert message.subject == "Back in stock · Wind Bike"
    assert "No item is reserved" in message.body
    assert message.locale == "en" and message.action[1] == "View product"
    assert message.after_action == "You get one email per request."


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
    due_again()
    assert len(run_worker()) == 1


@pytest.mark.parametrize("answer", [MailUnavailable, OSError])
def test_an_outage_of_minutes_does_not_end_the_request(
    checkout_data: Shop, answer: type[OSError]
) -> None:
    """Without a connection, and with one that never answers."""

    class Down:
        def send(self, message: MailMessage) -> None:
            raise answer

    def pass_minutes(minutes: int) -> None:
        with Session(database_engine()) as db, db.begin():
            db.execute(
                update(OutboxJob)
                .where(OutboxJob.status == "pending")
                .values(next_run_at=OutboxJob.next_run_at - timedelta(minutes=minutes))
            )

    buyer = visitor()
    sign_in(buyer)
    ask(buyer, checkout_data[1])
    stock(checkout_data[1], 1)
    assert queue_stock_mail(database_engine())
    for _ in range(30):
        deliver_mail(database_engine(), Down())
        pass_minutes(1)
    assert open_alerts() == 1
    pass_minutes(150)
    assert len(run_worker()) == 1
    # That one is known to be sent, so nothing follows.
    pass_minutes(150)
    assert (open_alerts(), proofs()) == (0, 0)
    assert run_worker() == []


def test_a_mail_without_any_answer_is_tried_a_few_times(checkout_data: Shop) -> None:
    tries = []

    class Silent:
        def send(self, message: MailMessage) -> None:
            tries.append(message)
            raise OSError

    buyer = visitor()
    sign_in(buyer)
    ask(buyer, checkout_data[1])
    stock(checkout_data[1], 1)
    while deliver_mail(database_engine(), Silent()) or queue_stock_mail(
        database_engine()
    ):
        due_again()
    assert len(tries) == max_mail_attempts
    assert open_alerts() == 0


def test_other_mail_goes_first_and_the_inbox_cap_spreads_the_rest(
    checkout_data: Shop,
) -> None:
    _, sku, _ = checkout_data
    buyer = visitor()
    sign_in(buyer)
    ask(buyer, sku)
    for other in more_versions(checkout_data):
        ask(buyer, other)
        stock(other, 1)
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
    assert used.status_code == 409
    assert used.json()["detail"]["code"] == "stock_alert_on"
    # Also when the time to confirm is over.
    with Session(database_engine()) as db, db.begin():
        db.execute(update(MailProof).values(expires_at=func.clock_timestamp()))
    assert confirm(token) == 409
    assert open_alerts() == 1
    stock(sku, 1)
    (message,) = run_worker()
    assert (message.recipient, message.purpose) == (email, stock_mail_kind)
    # Its one mail is out, so now the link is dead.
    assert confirm(token) == 400
    assert message.subject == "Back in stock · Wind Bike"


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
    # One open link for this address and version is enough.
    assert len(run_worker()) == 1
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


def test_nothing_of_a_guest_stays_after_the_one_mail(checkout_data: Shop) -> None:
    _, sku, _ = checkout_data
    guest, email = visitor(), f"{uuid4().hex}@example.test"
    ask_as_guest(guest, sku, email)
    first = link_token(run_worker())
    assert confirm(first) == 200
    # A second link for the same wish leaves no second trace.
    ask_as_guest(guest, sku, email)
    assert confirm(link_token(run_worker())) == 200
    assert (open_alerts(), proofs()) == (1, 1)
    stock(sku, 1)
    assert len(run_worker()) == 1
    assert (open_alerts(), proofs()) == (0, 0)
    assert traces(email) == set()


def test_a_link_nobody_confirmed_is_cleaned_up_after_it_ends(
    checkout_data: Shop,
) -> None:
    _, sku, _ = checkout_data
    unread, waiting = f"{uuid4().hex}@example.test", f"{uuid4().hex}@example.test"
    ask_as_guest(visitor(), sku, waiting)
    assert confirm(link_token(run_worker())) == 200
    ask_as_guest(visitor(), sku, unread)
    stock_alerts.drop_past_alerts(database_engine())
    assert proofs() == 2
    with Session(database_engine()) as db, db.begin():
        db.execute(update(MailProof).values(expires_at=func.clock_timestamp()))
    stock_alerts.drop_past_alerts(database_engine())
    assert traces(unread) == set()
    assert (open_alerts(), proofs()) == (1, 1)


def test_a_confirmed_request_ends_after_180_days(checkout_data: Shop) -> None:
    _, sku, _ = checkout_data
    buyer, guest = visitor(), f"{uuid4().hex}@example.test"
    email = sign_in(buyer)
    ask(buyer, sku)
    ask_as_guest(visitor(), sku, guest)
    assert confirm(link_token(run_worker())) == 200

    def days_later(days: int) -> None:
        with Session(database_engine()) as db, db.begin():
            db.execute(
                update(MailProof)
                .where(MailProof.purpose == "stock_alert")
                .values(used_at=MailProof.used_at - timedelta(days=days))
            )
        stock_alerts.drop_past_alerts(database_engine())

    days_later(179)
    assert open_alerts() == 2
    # Asking again starts the time again.
    ask(buyer, sku)
    days_later(1)
    assert (open_alerts(), proofs()) == (1, 1)
    assert traces(guest) == set()
    days_later(179)
    assert open_alerts() == 0
    assert buyer.get("/api/me/stock-alerts").json() == []
    with Session(database_engine()) as db:
        assert db.scalar(select(MailProof.id).where(MailProof.email == email)) is None


def test_every_link_of_a_guest_also_cancels(checkout_data: Shop) -> None:
    _, sku, _ = checkout_data
    guest, email = visitor(), f"{uuid4().hex}@example.test"
    cancel = "/api/stock-alerts/cancel"
    tokens = []
    for _ in range(2):
        ask_as_guest(guest, sku, email)
        tokens.append(link_token(run_worker()))
        assert confirm(tokens[-1]) == 200
    assert [confirm(token) for token in tokens] == [409, 409]
    assert (confirm("x" * 43), confirm(tokens[0][::-1])) == (400, 400)
    assert guest.post(cancel, json={"token": "x" * 43}).status_code == 400
    assert open_alerts() == 1
    assert guest.post(cancel, json={"token": tokens[0]}).status_code == 204
    assert guest.post(cancel, json={"token": tokens[1]}).status_code == 400
    assert [confirm(token) for token in tokens] == [400, 400]
    assert traces(email) == set()
    # Also before it is confirmed.
    ask_as_guest(guest, sku, email)
    token = link_token(run_worker())
    assert guest.post(cancel, json={"token": token}).status_code == 204
    assert confirm(token) == 400
    assert traces(email) == set()


@pytest.mark.parametrize(
    "moment, link, left",
    [
        # The first request is gone before the second one meets it: a new one stands.
        ("INSERT INTO stock_alerts", 0, 1),
        # The link that is being confirmed, and the first one a moment later.
        ("INSERT INTO stock_alerts", 1, 0),
        ("UPDATE mail_proof_tokens", 0, 0),
    ],
)
def test_confirm_and_cancel_at_the_same_moment(
    checkout_data: Shop, moment: str, link: int, left: int
) -> None:
    _, sku, _ = checkout_data
    guest, email = visitor(), f"{uuid4().hex}@example.test"
    tokens = []
    for _ in range(2):
        ask_as_guest(guest, sku, email)
        tokens.append(link_token(run_worker()))
        if len(tokens) == 1:
            assert confirm(tokens[0]) == 200
    cancelled: list[Future[int]] = []

    def cancel() -> int:
        body = {"token": tokens[link]}
        return visitor().post("/api/stock-alerts/cancel", json=body).status_code

    def press_cancel(*arguments: Any) -> None:
        if not cancelled and arguments[2].startswith(moment):
            cancelled.append(pool.submit(cancel))
            # It is done, or it waits for the confirmation.
            wait(cancelled, timeout=1)

    engine = database_engine()
    with ThreadPoolExecutor(1) as pool:
        event.listen(engine, "after_cursor_execute", press_cancel)
        try:
            assert confirm(tokens[1]) == 200
        finally:
            event.remove(engine, "after_cursor_execute", press_cancel)
        assert cancelled[0].result(timeout=30) == 204
    assert (open_alerts(), proofs()) == (left, left)


def test_a_version_without_a_price_cannot_be_bought(checkout_data: Shop) -> None:
    client, sku, _ = checkout_data
    buyer = visitor()
    sign_in(buyer)
    ask(buyer, sku)

    def price(amount: int | None) -> None:
        with Session(database_engine()) as db, db.begin():
            db.execute(
                update(Variant).where(Variant.sku == sku).values(price_vnd=amount)
            )

    price(None)
    stock(sku, 1)
    (version,) = client.get(f"/api/bikes/{sku}").json()["variants"]
    assert version["purchasable"] is False
    assert run_worker() == []
    for path, body in (
        ("/api/me/stock-alerts", {"sku": sku, "locale": "vi"}),
        ("/api/stock-alerts", {"sku": sku, "email": "a@example.test"}),
    ):
        assert buyer.post(path, json=body).status_code == 404
    price(1_000_000)
    (version,) = client.get(f"/api/bikes/{sku}").json()["variants"]
    assert version["purchasable"] is True
    assert len(run_worker()) == 1


def test_confirmations_have_their_own_small_cap(checkout_data: Shop) -> None:
    _, sku, _ = checkout_data
    email = f"{uuid4().hex}@example.test"
    for version in (sku, *more_versions(checkout_data)):
        ask_as_guest(visitor(), version, email)
    assert len(run_worker()) == 3
    # The mail this address needs for its orders is not used up.
    assert visitor().post("/api/auth/email/signup", json={"email": email}).is_success
    assert [message.purpose for message in run_worker()] == ["verify"]
    # Neither half an hour nor the clean-up of the limits opens it again that day.
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(MailProof).values(expires_at=func.clock_timestamp()),
        )
        db.execute(
            delete(LoginLimit).where(LoginLimit.window_start <= func.clock_timestamp())
        )
    ask_as_guest(visitor(), sku, email)
    assert run_worker() == []


def test_an_uncertain_mail_is_not_sent_again_after_a_sell_out(
    checkout_data: Shop,
) -> None:
    class Failing:
        def __init__(self, error: Exception) -> None:
            self.error = error

        def send(self, message: MailMessage) -> None:
            raise self.error

    _, sku, _ = checkout_data
    # Refused for sure: the request may wait. No answer: that mail may have arrived.
    for error, left in (
        (MailThrottled(None), 1),
        (MailUnavailable(), 1),
        (OSError(), 0),
    ):
        buyer = visitor()
        sign_in(buyer)
        ask(buyer, sku)
        stock(sku, 1)
        assert queue_stock_mail(database_engine())
        assert deliver_mail(database_engine(), Failing(error))
        stock(sku, 0)
        due_again()
        assert run_worker() == []
        assert open_alerts() == left
        stock(sku, 1)
        assert len(run_worker()) == left
        stock(sku, 0)


def test_quick_stock_changes_do_not_use_up_the_inbox(checkout_data: Shop) -> None:
    _, sku, _ = checkout_data
    buyer = visitor()
    sign_in(buyer)
    ask(buyer, sku)
    for _ in range(4):
        stock(sku, 1)
        assert queue_stock_mail(database_engine())
        stock(sku, 0)
        assert run_worker() == []
    stock(sku, 1)
    assert len(run_worker()) == 1


@pytest.mark.parametrize("as_guest", [False, True])
def test_a_deletion_by_the_release_before_ends_the_request(
    checkout_data: Shop, as_guest: bool
) -> None:
    """That release knows the proofs of an address, but not these requests."""
    _, sku, _ = checkout_data
    buyer = visitor()
    email = sign_in(buyer)
    if as_guest:
        ask_as_guest(visitor(), sku, email)
        assert confirm(link_token(run_worker())) == 200
    else:
        ask(buyer, sku)
    with Session(database_engine()) as db, db.begin():
        db.execute(delete(MailProof).where(MailProof.email == email))
        db.execute(
            update(User).where(User.email == email).values(email=f"gone-{uuid4()}@x.y")
        )
    assert open_alerts() == 0
    stock(sku, 1)
    assert run_worker() == []


def test_a_rollback_keeps_only_confirmed_requests(checkout_data: Shop) -> None:
    _, sku, _ = checkout_data
    sure, unsure = f"{uuid4().hex}@example.test", f"{uuid4().hex}@example.test"
    ask_as_guest(visitor(), sku, sure)
    assert confirm(link_token(run_worker())) == 200
    ask_as_guest(visitor(), sku, unsure)
    script = (Path(__file__).parents[2] / "deploy.sh").read_text()
    question = re.search(r'^ +f_stock_alerts .*\n +"(.+)"$', script, re.MULTILINE)
    assert question is not None
    with Session(database_engine()) as db, db.begin():
        assert db.scalar(text(question[1])) is False
    assert traces(unsure) == set()
    assert (open_alerts(), proofs()) == (1, 1)
    # The mail of the ended request opens nothing, for the older worker as well.
    assert run_worker() == []
    stock(sku, 1)
    assert [message.recipient for message in run_worker()] == [sure]
