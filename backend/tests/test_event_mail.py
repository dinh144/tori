"""One short mail when the store answers a warranty, a trade-in, a repair or a chat."""

import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import UUID, uuid4

import pytest
import test_checkout
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from test_abuse_limits import at, book, open_days, visitor
from test_account_deletion import desk_pages, desk_url, own_url, wait_until_blocking
from test_cash import sign_in
from test_checkout import create_paid_split_delivery, origin, staff_login
from test_rewards import past_order
from test_support import message, order_link
from test_warranty import deliver, order_units

from tori import account_mail
from tori.account_mail import (
    FakeMailtrap,
    Locale,
    MailMessage,
    MailRejected,
    deliver_mail,
    event_mail_text,
    order_mail_text,
    render_message,
)
from tori.db import database_engine
from tori.models import (
    MailProof,
    Order,
    OrderClaim,
    OutboxJob,
    RepairQuote,
    Store,
    SupportMessage,
    TradeIn,
    User,
    WarrantyRequest,
)
from tori.rates import local_time
from tori.support import locked

pytestmark = test_checkout.pytestmark
checkout_data = test_checkout.checkout_data
Data = tuple[TestClient, str, list[int]]
secret = "Ask for Minh, 0987654321"
threads = "/api/support/threads"


@pytest.fixture(autouse=True)
def environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ORIGIN", origin)
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])


def mails(email: str) -> list[MailMessage]:
    """Run the mail worker dry and return what it sent to this address."""
    mail = FakeMailtrap()
    while deliver_mail(database_engine(), mail):
        pass
    return [item for item in mail.messages if item.recipient == email]


def told(email: str) -> list[tuple[str, str]]:
    return [
        (item.purpose, item.link.removeprefix(origin))
        for item in mails(email)
        if item.purpose != "confirm_order"
    ]


def person() -> tuple[TestClient, str, UUID]:
    client = visitor(uuid4().hex)
    email = sign_in(client)
    with Session(database_engine()) as db:
        return client, email, db.scalars(select(User.id).filter_by(email=email)).one()


def desk(store: int | None) -> TestClient:
    client = visitor(uuid4().hex)
    staff_login(client, store)
    return client


def first_store() -> int:
    with Session(database_engine()) as db:
        return db.scalars(select(Store.id).order_by(Store.id)).first() or 0


def ordered_in(user_id: UUID, locale: str, days_ago: int) -> UUID:
    order_id = past_order(user_id)
    placed = datetime.now(UTC) - timedelta(days=days_ago)
    snapshot = {"request": {"locale": locale}, "reserved_at": placed.isoformat()}
    with Session(database_engine()) as db, db.begin():
        db.execute(update(Order).where(Order.id == order_id).values(snapshot=snapshot))
    return order_id


def trade_in(user_id: UUID, store: int) -> UUID:
    with Session(database_engine()) as db, db.begin():
        row = TradeIn(
            user_id=user_id,
            store_id=store,
            request_key=uuid4().hex,
            bike="Old city bike",
            condition="Rides well",
            status="requested",
            requested_at=func.now(),
            updated_at=func.now(),
        )
        db.add(row)
        db.flush()
        return row.id


def decide(client: TestClient, row: UUID, action: str, **body: Any) -> int:
    with Session(database_engine()) as db:
        revision = db.get_one(TradeIn, row).revision
    return client.post(
        f"/api/admin/trade-ins/{row}/{action}", json={"revision": revision, **body}
    ).status_code


def assessed(client: TestClient, staff: TestClient, store: int) -> str:
    """The visit of this customer or guest, ready for a quote."""
    [day] = open_days(store, 1)
    booked = book(client, store, at(day, 0))
    assert booked.status_code == 201, booked.text
    booking = str(booked.json()["id"])
    for revision, step in enumerate(("check-in", "complete"), 1):
        done = staff.post(
            f"/api/admin/bookings/{booking}/{step}", json={"revision": revision}
        )
        assert done.status_code == 200, done.text
    return booking


def send_quote(staff: TestClient, booking: str, previous: int = 0) -> int:
    labour = {"kind": "labour", "description": secret, "amount_vnd": 1, "minutes": 30}
    return staff.post(
        f"/api/admin/bookings/{booking}/quotes",
        json={"previous_version": previous, "reason": secret, "lines": [labour]},
    ).status_code


def chat(customer: TestClient, staff: TestClient, order: UUID | None = None) -> str:
    """A new chat that this staff member has taken."""
    asked = {**message("Hello"), **({"order_id": str(order)} if order else {})}
    opened = customer.post(threads, json=asked)
    assert opened.status_code == 200, opened.text
    thread = str(opened.json()["id"])
    assert staff.post(f"{threads}/{thread}/claim").status_code == 200
    return thread


def say(client: TestClient, thread: str, body: dict[str, str] | None = None) -> None:
    sent = client.post(f"{threads}/{thread}/messages", json=body or message(secret))
    assert sent.status_code == 200, sent.text


def warranty_asked(
    data: Data, locale: str = "vi"
) -> tuple[UUID, str, Callable[..., int]]:
    """An order with an open request, its address, and the store's next step."""
    _, sku, stores = data
    guest = visitor(uuid4().hex)
    order_id = create_paid_split_delivery(guest, sku, stores)
    unit = order_units(order_id)[0]
    deliver(unit.shipment_id, datetime.now(UTC))
    email = f"{uuid4().hex}@example.test"
    with Session(database_engine()) as db, db.begin():
        order = db.get_one(Order, order_id)
        order.snapshot = {
            **order.snapshot,
            "contact": {**order.snapshot["contact"], "email": email},
            "request": {**order.snapshot["request"], "locale": locale},
        }
        ask = WarrantyRequest(
            order_id=order_id,
            unit_id=unit.id,
            status="requested",
            fault="The headset creaks",
            requested_at=func.now(),
            updated_at=func.now(),
        )
        db.add(ask)
        db.flush()
        path = f"/api/admin/orders/{order_id}/warranty-requests/{ask.id}"
    staff = desk(stores[0])

    def move(previous: str, status: str) -> int:
        step = {"previous": previous, "status": status, "note": secret}
        return staff.post(path, json=step).status_code

    return order_id, email, move


def test_a_warranty_answer_is_mailed_once(checkout_data: Data) -> None:
    order_id, email, move = warranty_asked(checkout_data)
    answer = ("notify_warranty", f"/orders/{order_id}")
    assert move("requested", "accepted") == 200
    assert move("requested", "accepted") == 409
    assert told(email) == [answer]
    # Work in progress is not an answer; taking the promise back is a new one.
    assert move("accepted", "sent_to_brand") == 200
    assert told(email) == []
    assert move("sent_to_brand", "refused") == 200
    assert told(email) == [answer]


@pytest.mark.parametrize("locale", ["vi", "en"])
def test_a_warranty_mail_follows_the_language_of_the_order(
    checkout_data: Data, locale: Literal["vi", "en"]
) -> None:
    order_id, email, move = warranty_asked(checkout_data, locale)
    assert move("requested", "refused") == 200
    [mail] = [item for item in mails(email) if item.purpose == "notify_warranty"]
    expected_subject, instruction = order_mail_text["notify_warranty"][locale]
    assert mail.subject == expected_subject
    assert str(order_id)[:8].upper() in mail.body
    assert mail.body.splitlines()[-1] == instruction
    assert mail.action[1] == "Open order"


def test_a_trade_in_answer_and_a_refusal_are_mailed_once_each() -> None:
    _, email, user_id = person()
    store = first_store()
    staff, row = desk(store), trade_in(user_id, store)
    answer = ("trade_in_answer", "/account/trade-in")
    body = {"revision": 1, "credit_vnd": 19_999_999, "note": secret}
    path = f"/api/admin/trade-ins/{row}/quote"
    assert [staff.post(path, json=body).status_code for _ in range(2)] == [200, 409]
    assert told(email) == [answer]
    assert decide(staff, row, "decline", note=secret) == 200
    assert told(email) == [answer]


def test_a_trade_in_answer_names_the_request_by_its_number_day_and_store() -> None:
    known: list[list[Locale]] = [["vi"], ["en"], ["vi", "en"]]
    for locales in known:
        _, email, user_id = person()
        # Without an order the shop knows no language.
        if len(locales) == 1:
            ordered_in(user_id, locales[0], 1)
        with Session(database_engine()) as db:
            stores = {store.code: store.id for store in db.scalars(select(Store))}
        # In Vietnam the evening in UTC is already the next day.
        asked = {
            stores["hcmc"]: datetime(2026, 12, 9, 16, 59, tzinfo=UTC),
            stores["hanoi"]: datetime(2026, 12, 9, 17, 0, tzinfo=UTC),
        }
        numbers = []
        for store, sent_at in asked.items():
            row = trade_in(user_id, store)
            numbers.append(str(row)[:8].upper())
            with Session(database_engine()) as db, db.begin():
                db.get_one(TradeIn, row).requested_at = sent_at
            assert decide(desk(store), row, "quote", credit_vnd=1_000_000) == 200
            with Session(database_engine()) as db:
                [payload] = db.scalars(
                    select(OutboxJob.payload).where(
                        OutboxJob.payload["trade_in_id"].astext == str(row)
                    )
                )
            assert payload.keys() <= {"proof_id", "locale", "trade_in_id"}
        lines: list[dict[Locale, str]] = [
            {
                "vi": f"Yêu cầu {numbers[0]} · 09/12/2026 · Thành phố Hồ Chí Minh",
                "en": f"Request {numbers[0]} · 09/12/2026 · Ho Chi Minh City",
            },
            {
                "vi": f"Yêu cầu {numbers[1]} · 10/12/2026 · Hà Nội",
                "en": f"Request {numbers[1]} · 10/12/2026 · Hanoi",
            },
        ]
        texts = event_mail_text["trade_in_answer"]
        for item, line in zip(mails(email), lines, strict=True):
            assert item.body == "\n\n".join(line[name] for name in locales)
            assert item.action == ("Xem phản hồi", "Read response")
            assert item.subject == " / ".join(texts[name][0] for name in locales)


def test_two_trade_ins_of_one_day_and_store_get_mails_that_differ() -> None:
    _, email, user_id = person()
    store = first_store()
    staff = desk(store)
    rows = [trade_in(user_id, store) for _ in range(2)]
    for row in rows:
        assert decide(staff, row, "quote", credit_vnd=1_000_000, note=secret) == 200
    first, second = (item.body for item in mails(email))
    assert first != second
    for body, row in zip((first, second), rows, strict=True):
        assert body.count(str(row)[:8].upper()) == 2
        for typed in ("Old city bike", "Rides well", secret):
            assert typed not in body


def test_a_trade_in_mail_goes_out_when_the_request_is_gone() -> None:
    _, email, user_id = person()
    with Session(database_engine()) as db, db.begin():
        user = db.get_one(User, user_id)
        account_mail.notify_account(db, "trade_in_answer", user, trade_in_id=uuid4())
        # A job from before the mail named the request.
        account_mail.notify_account(db, "trade_in_answer", user)
    assert [item.body for item in mails(email)] == ["", ""]


def test_a_large_trade_in_is_mailed_only_after_the_administrator_approved() -> None:
    _, email, user_id = person()
    store = first_store()
    staff, admin, row = desk(store), desk(None), trade_in(user_id, store)
    assert decide(staff, row, "quote", credit_vnd=20_000_000) == 200
    assert told(email) == []
    # The administrator's refusal goes to the staff, not to the customer.
    assert decide(admin, row, "reject", note=secret) == 200
    assert told(email) == []
    assert decide(staff, row, "quote", credit_vnd=20_000_000) == 200
    assert told(email) == []
    assert decide(admin, row, "approve") == 200
    assert told(email) == [("trade_in_answer", "/account/trade-in")]


def test_each_repair_quote_is_mailed_once_to_an_account() -> None:
    client, email, _ = person()
    store = first_store()
    staff = desk(store)
    booking = assessed(client, staff, store)
    answer = ("repair_quote", f"/workshop/bookings/{booking}")
    assert [send_quote(staff, booking) for _ in range(2)] == [201, 409]
    assert told(email) == [answer]
    assert send_quote(staff, booking, 1) == 201
    assert told(email) == [answer]


def test_a_guest_gets_no_repair_mail_and_an_account_does() -> None:
    client, email, _ = person()
    store = first_store()
    staff, typed = desk(store), f"{uuid4().hex}@example.test"
    [day] = open_days(store, 1)
    booked = book(visitor(uuid4().hex), store, at(day, 0), typed)
    booking = booked.json()["id"]
    for revision, step in enumerate(("check-in", "complete"), 1):
        staff.post(f"/api/admin/bookings/{booking}/{step}", json={"revision": revision})
    assert send_quote(staff, booking) == 201
    assert send_quote(staff, assessed(client, staff, store)) == 201
    sent = FakeMailtrap()
    while deliver_mail(database_engine(), sent):
        pass
    quotes = [item for item in sent.messages if item.purpose == "repair_quote"]
    assert [item.recipient for item in quotes] == [email]


def test_a_chat_is_mailed_once_until_the_customer_writes_again() -> None:
    client, email, _ = person()
    staff = desk(first_store())
    thread = chat(client, staff)
    # Neither the customer's own words nor taking the chat sends anything.
    say(client, thread)
    assert told(email) == []
    reply = message(secret)
    say(staff, thread, reply)
    say(staff, thread, reply)
    say(staff, thread)
    assert told(email) == [("support_reply", "/support")]
    say(staff, thread)
    assert told(email) == []
    say(client, thread)
    say(staff, thread)
    say(staff, thread)
    assert told(email) == [("support_reply", "/support")]


def test_a_chat_about_a_guest_order_is_mailed_to_who_owns_the_order(
    checkout_data: Data,
) -> None:
    order_id, email, _ = warranty_asked(checkout_data, "en")
    guest, staff = order_link(order_id, timedelta(hours=1)), desk(first_store())
    thread = chat(guest, staff, order_id)
    say(staff, thread)
    # A guest reaches the chat through the order.
    [mail] = [item for item in mails(email) if item.purpose == "support_reply"]
    assert mail.link == f"{origin}/orders/{order_id}"
    assert mail.locale == "en" and mail.body == "Read the message in your order."
    assert mail.action[1] == "Open order"
    say(guest, thread)
    _, owner, owner_id = person()
    with Session(database_engine()) as db, db.begin():
        db.add(OrderClaim(order_id=order_id, user_id=owner_id))
    say(staff, thread)
    sent = FakeMailtrap()
    while deliver_mail(database_engine(), sent):
        pass
    replies = [item for item in sent.messages if item.purpose == "support_reply"]
    assert [(item.recipient, item.link) for item in replies] == [
        (owner, f"{origin}/support")
    ]


def test_account_mails_follow_the_language_of_the_newest_order() -> None:
    client, email, user_id = person()
    staff = desk(first_store())
    thread = chat(client, staff)
    seen = []
    for locale, days_ago in ((None, 0), ("vi", 9), ("en", 5), ("vi", 7)):
        if locale:
            ordered_in(user_id, locale, days_ago)
        say(client, thread)
        say(staff, thread)
        [mail] = mails(email)
        seen.append(mail.locale)
    # Without an order the shop knows no language and sends both, as other account mails.
    assert seen == [None, "vi", "en", "en"]


def test_the_mails_and_their_jobs_hold_no_words_of_the_store_or_personal_data(
    checkout_data: Data,
) -> None:
    _, buyer, move = warranty_asked(checkout_data)
    client, email, user_id = person()
    store = first_store()
    staff = desk(store)
    assert move("requested", "refused") == 200
    # Not in Ho Chi Minh City: its public name holds "Minh", a private word below.
    with Session(database_engine()) as db:
        hanoi = db.scalars(select(Store.id).filter_by(code="hanoi")).one()
    row = trade_in(user_id, hanoi)
    assert decide(desk(hanoi), row, "decline", note=secret) == 200
    booking = assessed(client, staff, store)
    assert send_quote(staff, booking) == 201
    say(staff, chat(client, staff))
    with Session(database_engine()) as db:
        for payload in db.scalars(
            select(OutboxJob.payload).where(OutboxJob.status == "pending")
        ):
            assert not {email, buyer, secret} & set(map(str, payload.values()))
    sent = FakeMailtrap()
    while deliver_mail(database_engine(), sent):
        pass
    mine = [
        item
        for item in sent.messages
        if item.recipient in (email, buyer) and item.purpose != "confirm_order"
    ]
    fixed = {
        "notify_warranty": order_mail_text["notify_warranty"]["vi"],
        **{
            purpose: (
                f"{texts['vi'][0]} / {texts['en'][0]}",
                "\n\n".join(filter(None, (texts["vi"][1], texts["en"][1]))),
            )
            for purpose, texts in event_mail_text.items()
        },
    }
    with Session(database_engine()) as db:
        sent_at = db.get_one(TradeIn, row).requested_at
    day = sent_at.astimezone(local_time).strftime("%d/%m/%Y")
    number = str(row)[:8].upper()
    subject, _ = fixed["trade_in_answer"]
    fixed["trade_in_answer"] = (
        subject,
        (f"Yêu cầu {number} · {day} · Hà Nội\n\nRequest {number} · {day} · Hanoi"),
    )
    assert {item.purpose: (item.subject, item.body) for item in mine} | {
        "notify_warranty": fixed["notify_warranty"]
    } == fixed
    for item in mine:
        if item.purpose == "notify_warranty":
            expected_subject, instruction = fixed[item.purpose]
            assert item.subject == expected_subject
            assert item.body.splitlines()[-1] == instruction
        for private in (secret, "0987654321", "Minh", email, buyer, "city bike"):
            assert private not in "\n".join(render_message(item))


class Refusing:
    def __init__(self) -> None:
        self.refused: list[str] = []

    def send(self, message: MailMessage) -> None:
        self.refused.append(message.purpose)
        raise MailRejected


def test_a_failed_mail_leaves_what_the_store_did(checkout_data: Data) -> None:
    order_id, _, move = warranty_asked(checkout_data)
    client, _, user_id = person()
    store = first_store()
    staff, row = desk(store), trade_in(user_id, store)
    mails("")
    assert move("requested", "accepted") == 200
    assert decide(staff, row, "quote", credit_vnd=1_000_000) == 200
    booking = assessed(client, staff, store)
    assert send_quote(staff, booking) == 201
    thread = chat(client, staff)
    say(staff, thread)
    adapter = Refusing()
    while deliver_mail(database_engine(), adapter):
        pass
    assert sorted(adapter.refused) == [
        "notify_warranty",
        "repair_quote",
        "support_reply",
        "trade_in_answer",
    ]
    with Session(database_engine()) as db:
        asked = db.scalars(select(WarrantyRequest).filter_by(order_id=order_id)).one()
        assert asked.status == "accepted"
        assert db.get_one(TradeIn, row).status == "quoted"
        assert db.get(RepairQuote, (UUID(booking), 1)) is not None
        assert db.get_one(SupportMessage, (UUID(thread), 2)).staff


def test_an_answer_never_waits_for_a_busy_customer() -> None:
    """A customer holds the account and then wants the row that the store holds."""
    client, email, user_id = person()
    store = first_store()
    staff, row = desk(store), trade_in(user_id, store)
    booking, thread = assessed(client, staff, store), chat(client, staff)
    with ThreadPoolExecutor(1) as pool, Session(database_engine()) as db:
        db.get_one(User, user_id, with_for_update=True)
        try:
            for work in (
                pool.submit(decide, staff, row, "quote", credit_vnd=1_000_000),
                pool.submit(send_quote, staff, booking),
                pool.submit(say, staff, thread),
            ):
                assert work.result(timeout=20) in (200, 201, None)
        finally:
            db.rollback()
    assert len(told(email)) == 3


def test_a_reply_during_the_deletion_of_the_account_leaves_no_mail() -> None:
    client, email, user_id = person()
    staff, admin = desk(first_store()), desk(None)
    thread = chat(client, staff)
    assert client.post(own_url).status_code == 200
    [asked] = [row for row in desk_pages(admin) if row["email"] == email]
    with ThreadPoolExecutor(1) as pool, Session(database_engine()) as db:
        locked(db, UUID(thread))
        account_mail.notify_account(db, "support_reply", db.get_one(User, user_id))
        db.flush()
        deleted = pool.submit(admin.post, f"{desk_url}/{asked['id']}/confirm")
        wait_until_blocking(db)
        db.commit()
        assert deleted.result(timeout=30).status_code == 204
    with Session(database_engine()) as db:
        assert db.scalars(select(MailProof).filter_by(email=email)).all() == []
    assert mails(email) == []
