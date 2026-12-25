import re
import shutil
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from uuid import uuid4

import demo_helpers
import pytest
from demo_helpers import activity_counts, run
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, func, select, update
from sqlalchemy.orm import Session

from tori.account_mail import MailMessage, deliver_mail, is_demo_activity
from tori.db import database_engine
from tori.demo_activity import (
    Activity,
    real_rows,
    seed_activity,
    seed_views,
)
from tori.demo_history import plan_history, weeks
from tori.demo_reviews import SampleReview, plan_reviews
from tori.main import app
from tori.models import (
    Assessment,
    Booking,
    CaptureDecision,
    DeskStockMovement,
    FrameSerial,
    HandoverEvent,
    Inventory,
    Order,
    OrderHistory,
    OrderLine,
    OrderUnit,
    OutboxJob,
    Payment,
    Product,
    ProductView,
    Refund,
    RepairQuote,
    Review,
    Service,
    Shipment,
    SupportThread,
    TradeIn,
    User,
    Variant,
    WarrantyRequest,
    WorkshopDay,
)
from tori.popularity import recent_days
from tori.rates import database_time, local_time
from tori.trade_in_credit import quote_validity

# A module name, so pytest finds the fixture.
empty_database = demo_helpers.empty_database


class NoMail:
    def __init__(self) -> None:
        self.sent: list[MailMessage] = []

    def send(self, message: MailMessage) -> None:
        self.sent.append(message)


def stock() -> dict[tuple[int, int, str], int]:
    with Session(database_engine()) as db:
        return {
            (row.store_id, row.variant_id, row.lot): row.on_hand - row.held
            for row in db.scalars(select(Inventory))
        }


def check_daily_stock(db: Session) -> None:
    """Walk every shelf from the end of the history back to its start, day by day."""
    moves: dict[tuple[int, int], Counter[date]] = defaultdict(Counter)

    def day(at: datetime) -> date:
        return at.astimezone(local_time).date()

    for row in db.scalars(select(DeskStockMovement)):
        moves[row.store_id, row.variant_id][day(row.recorded_at)] += row.delta
    goods = db.execute(
        select(OrderUnit, OrderLine.variant_id, Order.id, Shipment.shipped_at)
        .join(OrderLine, OrderLine.id == OrderUnit.line_id)
        .join(Order, Order.id == OrderLine.order_id)
        .outerjoin(Shipment, Shipment.id == OrderUnit.shipment_id)
    )
    for unit, variant, order_id, shipped in goods:
        steps = {
            step.operation: step.recorded_at
            for step in db.scalars(
                select(OrderHistory).where(OrderHistory.order_id == order_id)
            )
        }
        shelf = moves[unit.source_store_id, variant]
        left = shipped or steps.get("collect")
        if left is not None:
            shelf[day(left)] -= 1
        if left is not None and unit.disposition == "restored":
            shelf[day(max(steps.values()))] += 1
    on_hand: Counter[tuple[int, int]] = Counter()
    for shelf_row in db.scalars(select(Inventory)):
        on_hand[shelf_row.store_id, shelf_row.variant_id] += shelf_row.on_hand
    assert len(moves) >= 40
    for key, days in moves.items():
        stock_then = on_hand[key]
        for at in sorted(days, reverse=True):
            assert stock_then >= 0, (key, at)
            stock_then -= days[at]
        assert stock_then >= 0, key


def check_sample_words(engine: Engine, reviews: list[SampleReview]) -> None:
    """The samples speak of choosing a size, ordering, pickup, delivery and service."""
    with Session(engine) as db:
        goods = {
            slug: (kind, category, sizes)
            for slug, kind, category, sizes in db.execute(
                select(
                    Product.slug,
                    Product.kind,
                    Product.category,
                    func.count(Variant.options["size"].astext.distinct()),
                )
                .join(Variant, Variant.product_id == Product.id)
                .group_by(Product.id)
            )
        }

    def says(words: str, text: str) -> list[str]:
        return re.findall(rf"\b(?:{words})\b", text)

    assert {"helmet", "bike"} < {goods[review.slug][0] for review in reviews}
    assert "kids" in {goods[review.slug][1] for review in reviews}
    sized = 0
    for review in reviews:
        text = review.body.lower()
        kind, category, sizes = goods[review.slug]
        # How it fits, weighs, rides, looks or works is a claim about a real product.
        assert not says(
            "vừa|rộng|chật|ôm|lỏng|khít|tháng nữa|bé|nặng|nhẹ|cân|trọng lượng"
            "|yên|ngồi|tư thế|chồm|tay lái|với tay|thoải mái|dễ chịu|êm|cứng|mềm"
            "|đi làm|hằng ngày|hàng ngày|đi dạo|cuối tuần|đạp|chạy|dắt|cầm|dùng"
            "|quen|màu|kích thước|đẹp|xấu|chắc|tốt|kém|sản phẩm|chất lượng",
            text,
        ), text
        if says("cỡ", text):
            sized += 1
            assert sizes > 1 and kind != "helmet", (review.slug, text)
            assert category not in ("kids", "folding"), (review.slug, text)
        # A pickup is not told as a delivery, nor the other way round.
        delivery = review.plan.method == "cash_delivery"
        assert not says("quầy|đến nhận|giờ hẹn" if delivery else "người giao", text)
        # Fewer stars come with what went wrong at the shop, five stars with nothing.
        small, big = says("hơi|một lát", text), says("lâu|trễ|hai lần", text)
        assert (bool(small), bool(big)) == {
            5: (False, False),
            4: (True, False),
            3: (False, True),
        }[review.rating], (review.rating, text)
    assert sized


def test_demo_activity_is_opt_in_quiet_and_added_once(
    empty_database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The shop keeps cash off for customers; the seed turns it on for itself only.
    monkeypatch.setenv("TORI_CASH_ENABLED", "0")
    status, output = run("alembic", "upgrade", "head")
    assert status == 0, output
    status, output = run("tori.demo")
    assert status == 0, output
    assert activity_counts()["orders"] == 0
    before = stock()

    status, output = run("tori.demo", "--activity", "--orders", "60")
    assert status == 0, output
    first = activity_counts()
    assert 55 <= first["orders"] <= 65
    # 30 visits ahead, and the repairs of the bikes already sold.
    assert first["assessments"] == 34
    assert first["desk_stock_movements"] >= 40
    assert first["refunds"] == 2
    assert first["review_changes"] == 0
    with Session(database_engine()) as db:
        reviews = db.execute(
            select(Review, User.email, OrderLine.order_id, Product.kind)
            .join(User, User.id == Review.author_id)
            .join(OrderLine, OrderLine.id == Review.line_id)
            .join(Variant, Variant.id == OrderLine.variant_id)
            .join(Product, Product.id == Variant.product_id)
        ).all()
        assert len(reviews) == first["reviews"] >= 10
        assert {kind for *_, kind in reviews} > {"bike"}
        for review, email, order_id, _ in reviews:
            # Hidden from a release that has no label for it.
            assert review.sample_shown and review.hidden
            assert email.endswith("@demo-activity.test")
            assert db.get_one(Order, order_id).principal == review.author_id
            collected = select(func.max(OrderHistory.recorded_at)).where(
                OrderHistory.order_id == order_id, OrderHistory.operation == "collect"
            )
            delivered = select(func.max(Shipment.delivered_at)).where(
                Shipment.order_id == order_id
            )
            handed = db.scalar(delivered) or db.scalar(collected)
            assert handed is not None
            assert handed < review.created_at < database_time(db)
    after = stock()
    assert after.keys() == before.keys()
    assert all(after[row] >= before[row] for row in before)

    status, output = run("tori.demo", "--activity", "--orders", "60")
    assert status == 0, output
    assert "Added 0 orders, 0 workshop bookings, 0 stock receipts." in output
    assert "Added 0 days of simulated product views." in output
    assert activity_counts() == first
    # Another end day would be a second history.
    status, output = run("tori.demo", "--activity", "--until", "2026-11-30")
    assert status == 1, output
    assert "already has a demo history" in output
    assert activity_counts() == first

    engine = database_engine()
    # A shop filled by the older seed opened its accounts at the time of the seed.
    staff = User.email.like("nhan-vien-demo-%") | User.email.like("quan-tri-demo@%")
    with Session(engine) as db, db.begin():
        opened = db.scalars(select(User.created_at).where(staff)).first()
        db.execute(update(User).where(staff).values(created_at=func.now()))
    status, output = run("tori.demo", "--activity")
    assert status == 1, output
    assert "older version" in output and "fresh database" in output
    assert activity_counts() == first
    with Session(engine) as db, db.begin():
        db.execute(update(User).where(staff).values(created_at=opened))

    mail = NoMail()
    while deliver_mail(engine, mail):
        pass
    assert mail.sent == []
    with Session(engine) as db:
        statuses = set(db.scalars(select(OutboxJob.status)))
        assert statuses == {"done"}
        now = database_time(db)
        orders = list(db.scalars(select(Order)))
        assert all(
            is_demo_activity(order.snapshot["contact"]["email"]) for order in orders
        )
        placed = {
            order.id: datetime.fromisoformat(order.snapshot["reserved_at"])
            for order in orders
        }
        assert all(now - timedelta(days=184) < at <= now for at in placed.values())
        assert len({at.date() for at in placed.values()}) >= 30
        # The money adds up: cash taken is the order's total, refunds stay below it.
        for payment in db.scalars(select(Payment)):
            order = db.get_one(Order, payment.order_id)
            assert payment.expected_minor == order.snapshot["quote"]["total_minor"]
            taken = db.scalar(
                select(func.sum(CaptureDecision.amount_minor)).where(
                    CaptureDecision.order_id == order.id
                )
            )
            assert taken in (None, payment.expected_minor)
            back = select(func.sum(Refund.amount_minor))
            assert (db.scalar(back.where(Refund.order_id == order.id)) or 0) <= (
                taken or 0
            )
        for row in db.scalars(select(OrderHistory)):
            assert placed[row.order_id] - timedelta(minutes=1) <= row.recorded_at <= now
        for shipment in db.scalars(
            select(Shipment).where(Shipment.shipped_at.is_not(None))
        ):
            assert shipment.shipped_at is not None
            assert placed[shipment.order_id] <= shipment.shipped_at
            assert (
                shipment.delivered_at is None
                or shipment.shipped_at <= shipment.delivered_at
            )
            # Nobody carries these parcels, so there is no made-up number.
            assert shipment.tracking == "Dữ liệu demo"
        received = list(db.scalars(select(DeskStockMovement.recorded_at)))
        assert all(
            now - timedelta(days=185) < at < now - timedelta(days=90) for at in received
        )
        # Each bike: bought, handed over, repaired, then a warranty request.
        for asked in db.scalars(select(WarrantyRequest)):
            handed = db.scalars(
                select(OrderHistory.recorded_at).where(
                    OrderHistory.order_id == asked.order_id,
                    OrderHistory.operation == "collect",
                )
            ).one()
            buyer = db.get_one(Order, asked.order_id).principal
            quotes = list(
                db.scalars(
                    select(RepairQuote)
                    .join(
                        Assessment, Assessment.booking_id == RepairQuote.assessment_id
                    )
                    .where(Assessment.principal == buyer)
                )
            )
            assert quotes
            for quote in quotes:
                visit = db.get_one(Booking, quote.assessment_id)
                work = db.get_one(Booking, quote.work_booking_id)
                assert visit.completed_at and quote.decided_at and work.completed_at
                assert placed[asked.order_id] < handed < visit.starts_at
                assert visit.completed_at < quote.issued_at < quote.decided_at
                assert quote.decided_at < work.starts_at < work.completed_at
                assert work.completed_at < asked.requested_at <= asked.updated_at < now
        assert db.scalar(select(func.count()).select_from(FrameSerial)) == db.scalar(
            select(func.count()).select_from(HandoverEvent)
        )
        # Without ImageMagick the shop takes no photos, so no trade-ins either.
        photos = shutil.which("magick") or shutil.which("convert")
        assert set(db.scalars(select(TradeIn.status))) == (
            {"requested", "quoted", "declined"} if photos else set()
        )
        # A quote holds for 30 days from the day it was given, also in the past.
        for old_bike in db.scalars(select(TradeIn)):
            assert old_bike.expires_at == (
                old_bike.updated_at + quote_validity
                if old_bike.status == "quoted"
                else None
            )
        assert db.scalar(select(func.count()).select_from(SupportThread)) == 10
        check_daily_stock(db)
        still_due = select(Order.deadline).join(Payment, Payment.order_id == Order.id)
        assert all(
            at > now for at in db.scalars(still_due.where(Payment.state == "cash_due"))
        )


def test_demo_activity_skips_a_booking_whose_workshop_day_is_closed(
    empty_database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    status, output = run("alembic", "upgrade", "head")
    assert status == 0, output
    status, output = run("tori.demo")
    assert status == 0, output
    engine = database_engine()
    activity = Activity(engine, app, plan_history(engine, date.today()))
    # Bookings 1 and 15 both fall on the Hanoi workshop three days ahead.
    with Session(engine) as db, db.begin():
        today = database_time(db).astimezone(local_time).date()
        closed = db.execute(
            update(WorkshopDay)
            .where(
                WorkshopDay.store_id == activity.stores["hanoi"],
                WorkshopDay.day == today + timedelta(days=3),
            )
            .values(intervals=[])
            .returning(WorkshopDay.day)
        ).all()
        assert len(closed) == 1

    assert activity.run_booking(1) == "full"
    assert activity.run_booking(2) == "added"
    assert activity.run_booking(15) == "full"
    assert activity.run_booking(16) == "added"
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Assessment)) == 2
    # Booking 29 falls there too; a full day is not reported as a taken key.
    _, stuck, taken, full = seed_activity(engine, orders=20)
    assert stuck == [] and taken == []
    assert full == [f"demo-activity-booking-{number:02}" for number in (1, 15, 29)]


def test_demo_activity_leaves_the_workshop_out_while_its_service_is_switched_off(
    empty_database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TORI_CASH_ENABLED", "0")
    status, output = run("alembic", "upgrade", "head")
    assert status == 0, output
    status, output = run("tori.demo")
    assert status == 0, output

    def switch(active: bool) -> None:
        with Session(database_engine()) as db, db.begin():
            db.get_one(Service, "repair-assessment").active = active

    switch(False)
    status, output = run("tori.demo", "--activity", "--orders", "20")
    assert status == 0, output
    assert "Traceback" not in output
    assert "repair-assessment is switched off" in output
    counts = activity_counts()
    assert counts["orders"] > 0 and counts["assessments"] == 0
    # The service comes back: a rerun adds only what was left out.
    switch(True)
    status, output = run("tori.demo", "--activity", "--orders", "20")
    assert status == 0, output
    assert "switched off" not in output
    again = activity_counts()
    assert again["assessments"] > 0 and again["orders"] == counts["orders"]


def test_demo_history_is_the_same_plan_for_the_same_seed_and_end_day(
    empty_database: None,
) -> None:
    status, output = run("alembic", "upgrade", "head")
    assert status == 0, output
    status, output = run("tori.demo")
    assert status == 0, output
    engine = database_engine()
    until = date(2026, 12, 25)
    history = plan_history(engine, until)
    assert history == plan_history(engine, until)
    assert history != plan_history(engine, until, seed=1)
    assert len(history.orders) == 400
    assert len({plan.customer for plan in history.orders}) >= 55
    placed = [plan.placed for plan in history.orders if plan.placed]
    first = until - timedelta(weeks=weeks)
    assert all(first <= at.date() < until for at in placed)

    reviews = plan_reviews(engine, history, 2026, 400)
    assert reviews == plan_reviews(engine, history, 2026, 400)
    assert history == plan_history(engine, until)
    assert len(reviews) == 80
    assert sum(review.plan.bike for review in reviews) >= 25
    with Session(engine) as db:
        bikes = set(db.scalars(select(Product.slug).where(Product.kind == "bike")))
        # A slug starts with the maker's name.
        brands = {slug.split("-")[0] for slug in db.scalars(select(Product.slug))}
    assert sum(review.slug in bikes for review in reviews) == 25
    assert len({(review.slug, review.plan.customer) for review in reviews}) == 80
    assert {review.rating for review in reviews} == {3, 4, 5}
    # Real brands: nothing about safety, defects, prizes, rivals or speed.
    claims = (
        "an toàn",
        "lỗi",
        "hỏng",
        "gãy",
        "giải thưởng",
        "tốt nhất",
        "hơn xe",
        "hãng",
        "nhanh hơn",
        "km",
        "%",
        "bền",
    )
    for review in reviews:
        text = review.body.lower()
        assert not [word for word in (*claims, *brands) if word in text], text
    check_sample_words(engine, reviews)
    # Weekends are two days in seven, but draw more than that share.
    assert sum(at.weekday() >= 5 for at in placed) > len(placed) * 0.33
    assert sum(len(plan.basket) > 1 for plan in history.orders) > 200
    delivered = [p for p in history.orders if p.method == "cash_delivery" and p.placed]
    assert 0.08 < sum(p.late_days > 0 for p in delivered) / len(delivered) < 0.22


def test_demo_activity_refuses_a_shop_with_real_customers(
    empty_database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    status, output = run("alembic", "upgrade", "head")
    assert status == 0, output
    status, output = run("tori.demo")
    assert status == 0, output
    engine = database_engine()
    visitor, booking = uuid4(), uuid4()
    with Session(engine) as db, db.begin():
        db.add(User(id=visitor, email="visitor@example.test", password_hash="none"))
        db.flush()
        # An account alone is no reason to stop.
        assert real_rows(db) is None
        day = db.scalars(select(WorkshopDay).order_by(WorkshopDay.day.desc())).first()
        service = db.get_one(Service, "repair-assessment")
        assert day is not None
        starts = datetime.combine(day.day, time(9), local_time)
        visit = Booking(
            id=booking,
            service_code=service.code,
            service_revision=service.revision,
            name=service.name_en,
            store_id=day.store_id,
            day=day.day,
            starts_at=starts,
            ends_at=starts + timedelta(minutes=30),
            state="booked",
            gross_minor=0,
            discount_minor=0,
            net_minor=0,
            policy={},
        )
        # A guest books without an account.
        assessment = Assessment(
            booking_id=booking,
            principal=uuid4(),
            request_key="real",
            request_data={},
            response_data={},
        )
        trade_in = TradeIn(
            user_id=visitor,
            store_id=day.store_id,
            request_key="real",
            bike="Bike",
            condition="Used",
            status="requested",
            requested_at=starts,
            updated_at=starts,
        )
        for rows, name in (
            ((visit, assessment), "workshop bookings"),
            ((SupportThread(customer_id=visitor, first_id=uuid4()),), "support chats"),
            ((trade_in,), "trade-ins"),
        ):
            with db.begin_nested() as undo:
                for row in rows:
                    db.add(row)
                    db.flush()
                assert real_rows(db) == name
                undo.rollback()
        db.add(SupportThread(customer_id=visitor, first_id=uuid4()))
    before = activity_counts()
    status, output = run("tori.demo", "--activity", "--orders", "20")
    assert status == 1, output
    assert "support chats of real customers, so nothing was changed" in output
    assert activity_counts() == before

    history = plan_history(engine, date.today(), orders=20)
    with monkeypatch.context() as patch:
        patch.setattr(
            "tori.demo_activity.customer_email", lambda number: "real@example.test"
        )
        Activity(engine, app, history).place(history.orders[0], 0)
    before = activity_counts()
    status, output = run("tori.demo", "--activity", "--orders", "20")
    assert status == 1, output
    assert "orders of real customers, so nothing was changed" in output
    assert activity_counts() == before


def demo_views() -> list[tuple[date, str, int, bool]]:
    with Session(database_engine()) as db:
        return [
            (day, slug, views, demo)
            for day, slug, views, demo in db.execute(
                select(
                    ProductView.day, Product.slug, ProductView.views, ProductView.demo
                )
                .join(Product)
                .order_by(ProductView.day, Product.slug, ProductView.demo)
            )
        ]


def test_demo_views_are_marked_and_the_same_on_a_rerun(
    empty_database: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TORI_CASH_ENABLED", "1")
    status, output = run("alembic", "upgrade", "head")
    assert status == 0, output
    status, output = run("tori.demo")
    assert status == 0, output
    assert demo_views() == []
    engine = database_engine()
    until = date.today()
    history = plan_history(engine, until, orders=20)
    added = seed_views(engine, history, until)
    first = demo_views()
    assert added == len(first) > 0
    assert all(demo and views > 0 for _, _, views, demo in first)
    days = {day for day, *_ in first}
    assert (min(days), max(days)) == (
        until - timedelta(days=recent_days),
        until - timedelta(days=1),
    )
    # A real view of the same product and day stands beside the demo one.
    with Session(engine) as db, db.begin():
        slug = first[-1][1]
        product = db.scalars(select(Product).where(Product.slug == slug)).one()
        db.add(ProductView(day=first[-1][0], product_id=product.id, views=5))
    assert seed_views(engine, history, until) == 0
    assert [row for row in demo_views() if row[3]] == first
    with Session(engine) as db, db.begin():
        db.execute(delete(ProductView))
    seed_views(engine, history, until)
    assert demo_views() == first
    # The popular order is not simply the default one.
    popular = [
        card["slug"]
        for card in TestClient(app)
        .get("/api/bikes", params={"sort": "popular", "limit": 100})
        .json()
    ]
    assert popular != sorted(popular)
