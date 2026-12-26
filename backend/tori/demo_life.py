"""What follows the demo orders: frame numbers and handover checks of the bikes sold,
repairs, warranty requests, support chats and trade-ins.

Like the orders, each step goes through the shop's own API under a fixed key and is then
given its planned time. Planned times are whole seconds and the clock's are not, so a row
that still has microseconds is one a crash left unmoved, and a rerun takes it on.
Repairs are labour only: a part needs reviewed fit evidence, and the seed has none.
"""

import shutil
import struct
import zlib
from datetime import datetime, time, timedelta
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from tori.demo_activity import (
    Activity,
    back,
    customer_email,
    demo_order,
    move_back,
    reached,
)
from tori.demo_history import Plan, default_orders, moment, store_codes
from tori.models import (
    Appointment,
    Assessment,
    Booking,
    HandoverEvent,
    Order,
    OrderHistory,
    OrderLine,
    OrderUnit,
    PickupSlot,
    Quote,
    RepairPayment,
    RepairQuote,
    ReturnPhoto,
    Service,
    SupportMessage,
    SupportThread,
    TillShift,
    TradeIn,
    User,
    WarrantyRequest,
    WorkshopDay,
)
from tori.rates import database_time, local_time
from tori.trade_in_credit import quote_validity

repair_count = 25
# A bike handed over later than this before the end day has no repair or warranty yet.
settled_in = timedelta(days=10)
# Where in the time since the handover the first and the second repair of a bike fall;
# a warranty request comes after both.
repair_at = (0.35, 0.6)
warranty_at = 0.8

labour = (
    ("Căn chỉnh phanh trước và sau", 120_000, 30),
    ("Căn chỉnh bộ đề", 150_000, 45),
    ("Cân vành bánh sau", 180_000, 60),
    ("Vệ sinh và tra dầu xích", 100_000, 30),
    ("Siết lại cổ lái và kiểm tra ốc", 80_000, 15),
)
warranty_paths = (
    (),
    ("accepted",),
    ("accepted", "sent_to_brand"),
    ("accepted", "sent_to_brand", "repaired"),
    ("accepted", "repaired", "closed"),
    ("refused",),
)
faults = (
    "Phanh sau kêu khi trời mưa.",
    "Cần đề sau phản hồi chậm.",
    "Trục giữa có tiếng lạch cạch khi đạp mạnh.",
    "Đèn trước không sáng ổn định.",
    "Vành sau bị lệch dù mới đi ít.",
    "Sơn khung bị xước.",
)
step_notes = {
    "accepted": "Cửa hàng đã nhận yêu cầu, mời mang xe tới kiểm tra.",
    "sent_to_brand": "Đã gửi thông tin cho hãng.",
    "repaired": "Đã xử lý xong, xe chạy bình thường.",
    "closed": "Khách đã nhận lại xe.",
    "refused": "Vết xước do va chạm khi sử dụng, không thuộc phạm vi bảo hành.",
}
# How many days before the end each chat starts, how it ends, and what is written.
chats = (
    (150, "closed", "Cửa hàng mở cửa đến mấy giờ?", "Giờ mở cửa ghi ở trang Cửa hàng."),
    (118, "closed", "Lốp 700x28 có lắp được cho vành đường trường không?",
     "Bạn mang xe tới, xưởng sẽ đo vành và kiểm tra giúp."),
    (87, "closed", "Do you check a bike before it is picked up?",
     "Yes, the workshop checks every bike before the handover."),
    (55, "closed", "Tôi muốn đổi giờ đến nhận hàng thì làm thế nào?",
     "Bạn mở trang đơn hàng và chọn giờ nhận khác."),
    (30, "answered", "Bao lâu thì nên bảo dưỡng xe một lần?",
     "Bạn nên kiểm tra xe sáu tháng một lần."),
    (16, "answered", "Can I try a bike before buying it?",
     "Yes, you can book a test ride on the bike's page."),
    (9, "answered", "Khóa xe có kèm chìa dự phòng không?",
     "Thông tin này ghi ở trang sản phẩm, bạn xem giúp nhé."),
    (3, "open", "Xe gấp có mang lên tàu được không?", ""),
    (2, "open", "Is there a place to park at the store?", ""),
    (1, "open", "Tôi cần tư vấn cỡ mũ bảo hiểm.", ""),
)  # fmt: skip
# How many days before the end, the credit offered (none: refused; 0: no answer yet).
old_bikes = (
    (120, 3_500_000, "Xe đạp thành phố cũ", "Đã đi ba năm, phanh và đề còn tốt."),
    (75, 6_200_000, "Xe địa hình cũ, khung nhôm", "Phuộc trước còn êm, lốp hơi mòn."),
    (40, None, "Xe đạp trẻ em cũ", "Khung có vết nứt nhỏ gần cổ lái."),
    (5, 0, "Xe đường trường cũ", "Xước nhẹ ở tay lái, bánh còn thẳng."),
    (2, 0, "Xe gấp cũ", "Bản lề chắc, xích cần thay."),
)


def scaled_count(count: int, orders: int) -> int:
    return max(1, round(count * orders / default_orders))


def plain_photo() -> bytes:
    """A grey PNG: no real bike and no real person."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", 640, 480, 8, 0, 0, 0, 0)
    pixels = zlib.compress((b"\0" + b"\xb4" * 640) * 480)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", pixels)
        + chunk(b"IEND", b"")
    )


def moved(at: datetime | None) -> bool:
    return at is not None and not at.microsecond


class Life:
    def __init__(
        self, activity: Activity, plans: list[Plan], end: datetime, size: int
    ) -> None:
        self.shop = activity
        self.engine = activity.engine
        self.end = end
        self.size = size
        self.bikes = [plan for plan in plans if plan.bike and plan.outcome == "collect"]
        # The customers who came first, so that each has an account by then.
        self.early = sorted(activity.joined, key=lambda email: activity.joined[email])

    def user(self, db: Session, email: str) -> UUID:
        return db.scalars(select(User.id).where(User.email == email)).one()

    def buyer(self, email: str) -> TestClient:
        return self.shop.client(email, "customer", None)

    def sold(self, plan: Plan) -> tuple[UUID, UUID, datetime] | None:
        """The order, the bike and the time of the handover, if it was handed over."""
        with Session(self.engine) as db:
            order = db.scalar(demo_order(plan.key, customer_email(plan.customer)))
            if order is None or reached(db, order.id) != "cash_received":
                return None
            unit = db.scalars(
                select(OrderUnit.id)
                .join(OrderLine)
                .where(OrderLine.order_id == order.id, OrderLine.size.is_not(None))
            ).one()
            at = db.scalars(
                select(OrderHistory.recorded_at).where(
                    OrderHistory.order_id == order.id,
                    OrderHistory.operation == "collect",
                )
            ).one()
            return order.id, unit, at

    def check(self, plan: Plan) -> bool:
        """The frame number and the check at the desk; both ledgers are append-only,
        so they keep the time of the seed run."""
        sold = self.sold(plan)
        if sold is None:
            return False
        order_id, unit, _ = sold
        with Session(self.engine) as db:
            if db.scalar(
                select(HandoverEvent.id).where(HandoverEvent.bike_unit_id == unit)
            ):
                return False
        staff = self.shop.staff(plan.store)
        desk = f"/api/admin/orders/{order_id}"
        serial = staff.put(
            f"{desk}/units/{unit}/serial",
            headers=self.shop.headers,
            json={"serial": f"DEMO-{plan.key[-3:]}", "previous": None},
        )
        assert serial.status_code == 200, serial.text
        self.shop.post(
            staff,
            f"{desk}/handover",
            plan.key,
            {
                "bike_unit_id": str(unit),
                "unit_id": str(unit),
                "previous": 0,
                "kind": "inspection",
            },
        )
        return True

    # Repairs --------------------------------------------------------------

    def free_day(self, store_id: int) -> tuple[datetime, list[list[int]]]:
        """The opening of the last workshop day nobody has booked, and its hours."""
        with Session(self.engine) as db:
            day = db.scalar(
                select(WorkshopDay)
                .where(
                    WorkshopDay.store_id == store_id,
                    WorkshopDay.day > database_time(db).astimezone(local_time).date(),
                    WorkshopDay.intervals != [],
                    ~select(Booking.id)
                    .where(
                        Booking.store_id == WorkshopDay.store_id,
                        Booking.day == WorkshopDay.day,
                    )
                    .exists(),
                )
                .order_by(WorkshopDay.day.desc())
            )
            assert day is not None, "no free workshop day: run python -m tori.demo"
            opens = timedelta(minutes=day.intervals[0][0])
            midnight = datetime.combine(day.day, time.min, local_time)
            return midnight + opens, day.intervals

    def move_booking(
        self, db: Session, booking: Booking, at: datetime, hours: list[list[int]]
    ) -> None:
        length = booking.ends_at - booking.starts_at
        db.execute(
            insert(WorkshopDay)
            .values(store_id=booking.store_id, day=at.date(), intervals=hours)
            .on_conflict_do_nothing()
        )
        booking.day = at.date()
        booking.starts_at = at
        booking.ends_at = at + length

    def repair(self, number: int, plan: Plan, share: float) -> bool:
        sold = self.sold(plan)
        if sold is None:
            return False
        handed = sold[2]
        day = (handed + (self.end - handed) * share).astimezone(local_time).date()
        visit = moment(day, 9 + number % 6)
        work_at = moment(day + timedelta(days=1), 9 + number % 5)
        key = f"demo-activity-repair-{number:02}"
        email = customer_email(plan.customer)
        store_id = self.shop.stores[plan.store]
        with Session(self.engine) as db:
            found = db.scalar(
                select(Assessment).where(
                    Assessment.principal == self.user(db, email),
                    Assessment.request_key == key,
                )
            )
            booking_id = found.booking_id if found else None
            if booking_id and moved(db.get_one(Booking, booking_id).completed_at):
                return False
            revision = db.get_one(Service, "repair-assessment").revision
        opens, hours = self.free_day(store_id)
        buyer, staff = self.buyer(email), self.shop.staff(plan.store)
        if booking_id is None:
            booking_id = UUID(
                self.shop.post(
                    buyer,
                    "/api/bookings/assessments",
                    key,
                    {
                        "store_id": store_id,
                        "starts_at": opens.isoformat(),
                        "service_revision": revision,
                    },
                )["id"]
            )
        for state, action in (("booked", "check-in"), ("checked_in", "complete")):
            with Session(self.engine) as db:
                booking = db.get_one(Booking, booking_id)
                now, at = booking.state, booking.revision
            if now == state:
                self.shop.post(
                    staff,
                    f"/api/admin/bookings/{booking_id}/{action}",
                    f"{key}-{action}",
                    {"revision": at},
                )
        words, price, minutes = labour[number % len(labour)]
        desk = f"/api/admin/bookings/{booking_id}"
        with Session(self.engine) as db:
            quoted = db.get(RepairQuote, (booking_id, 1)) is not None
        if not quoted:
            self.shop.post(
                staff,
                f"{desk}/quotes",
                f"{key}-quote",
                {
                    "previous_version": 0,
                    "reason": "Dữ liệu demo: báo giá sau khi kiểm tra xe",
                    "starts_at": (opens + timedelta(hours=2)).isoformat(),
                    "lines": [
                        {
                            "kind": "labour",
                            "description": words,
                            "amount_vnd": price,
                            "minutes": minutes,
                        }
                    ],
                },
            )
        self.shop.post(
            buyer,
            f"/api/bookings/{booking_id}/consent",
            f"{key}-consent",
            {"version": 1, "decision": "accepted"},
        )
        # The shop takes a work report only once the work has started.
        with Session(self.engine) as db, db.begin():
            work = db.get_one(Booking, self.work_id(db, booking_id))
            booked = work.state == "booked"
            if booked:
                self.move_booking(db, work, work_at, hours)
        if booked:
            self.shop.post(
                staff,
                f"{desk}/repair-work",
                f"{key}-work",
                {"version": 1, "minutes_worked": minutes, "finished": True},
            )
        with Session(self.engine) as db, db.begin():
            booking = db.get_one(Booking, booking_id)
            visit_row = db.get_one(Assessment, booking_id)
            delta = booking.starts_at - visit
            days = (booking.day - visit.date()).days
            for name in ("request_data", "response_data"):
                setattr(visit_row, name, back(getattr(visit_row, name), delta, days))
            self.move_booking(db, booking, visit, hours)
            booking.checked_in_at = visit
            booking.completed_at = booking.ends_at
            visit_row.events = [
                {
                    **event,
                    "recorded_at": (
                        visit if event["action"] == "check-in" else booking.ends_at
                    ).isoformat(),
                }
                for event in visit_row.events
            ]
            quote = db.get_one(RepairQuote, (booking_id, 1))
            quote.issued_at = booking.ends_at + timedelta(minutes=10)
            quote.decided_at = booking.ends_at + timedelta(minutes=40)
            quote.starts_at = work_at
            work = db.get_one(Booking, self.work_id(db, booking_id))
            work.completed_at = work.ends_at
            work.policy = {**work.policy, "reported_at": work.ends_at.isoformat()}
        return True

    def repair_payment(self, number: int, plan: Plan) -> bool:
        """The cash for one finished repair, in a till opened and counted for it."""
        key = f"demo-activity-repair-{number:02}"
        with Session(self.engine) as db:
            visit = db.scalar(
                select(Assessment).where(
                    Assessment.principal
                    == self.user(db, customer_email(plan.customer)),
                    Assessment.request_key == key,
                )
            )
            if visit is None:
                return False
            booking_id = visit.booking_id
            price = labour[number % len(labour)][1]
            work = db.get_one(Booking, self.work_id(db, booking_id))
            store_id, paid = work.store_id, work.order_id is not None
            # A demo shop from before repair payments: the desk takes no money for it.
            if db.get_one(RepairQuote, (booking_id, 1)).payment_untracked:
                return False
            assert work.completed_at is not None, "its repair is not finished"
            at = work.completed_at + timedelta(minutes=15)
        in_till = (
            select(TillShift, Order)
            .join(Appointment, Appointment.slot_id == TillShift.slot_id)
            .join(Order, Order.id == Appointment.order_id)
            .join(RepairPayment, RepairPayment.order_id == Order.id)
            .where(RepairPayment.assessment_id == booking_id)
        )

        def shift_now() -> tuple[UUID, datetime | None]:
            with Session(self.engine) as db:
                shift = db.execute(in_till).one()[0]
                return shift.id, shift.closed_at

        if paid and moved(shift_now()[1]):
            return False
        staff = self.shop.staff(plan.store)
        till = f"/api/admin/till/{store_id}"
        if not paid:
            self.shop.post(staff, till, f"{key}-till", {"opening_vnd": 0})
            self.shop.post(
                staff,
                f"/api/admin/bookings/{booking_id}/payment",
                f"{key}-payment",
                {"received_minor": price},
            )
        shift_id, closed_at = shift_now()
        if closed_at is None:
            self.shop.post(
                staff,
                f"{till}/{shift_id}/close",
                f"{key}-count",
                {"counted_vnd": price, "note": "Dữ liệu demo"},
            )
        with Session(self.engine) as db, db.begin():
            shift, order = db.execute(in_till).one()
            real = datetime.fromisoformat(order.snapshot["reserved_at"])
            delta = real - at
            days = (real.astimezone(local_time).date() - at.date()).days
            quote = db.get_one(Quote, order.quote_id)
            move_back([order], delta, days, "deadline", "snapshot")
            move_back([quote], delta, days, "expires_at", "snapshot")
            for step in db.scalars(
                select(OrderHistory).where(OrderHistory.order_id == order.id)
            ):
                step.recorded_at = at
            slot = db.get_one(PickupSlot, shift.slot_id)
            # Off the full hour: the pickup times of the demo orders start there.
            shift.opened_at = slot.starts_at = at - timedelta(minutes=50)
            shift.closed_at = slot.ends_at = at + timedelta(minutes=5)
        return True

    def work_id(self, db: Session, booking_id: UUID) -> UUID:
        work = db.get_one(RepairQuote, (booking_id, 1)).work_booking_id
        assert work is not None
        return work

    # Warranty -------------------------------------------------------------

    def warranty(self, number: int, plan: Plan) -> bool:
        sold = self.sold(plan)
        if sold is None:
            return False
        order_id, unit, handed = sold
        asked = (handed + (self.end - handed) * warranty_at).replace(microsecond=0)
        gap = (self.end - asked) / 6
        path = warranty_paths[number % len(warranty_paths)]
        mine = select(WarrantyRequest).where(WarrantyRequest.unit_id == unit)
        with Session(self.engine) as db:
            row = db.scalar(mine)
            if row is not None and moved(row.updated_at):
                return False
        if row is None:
            self.shop.post(
                self.buyer(customer_email(plan.customer)),
                f"/api/orders/{order_id}/warranty-requests",
                f"demo-activity-warranty-{number:02}",
                {"unit_id": str(unit), "fault": faults[number % len(faults)]},
            )
        with Session(self.engine) as db:
            row = db.scalars(mine).one()
            request_id, status = row.id, row.status
        states = ("requested", *path)
        for previous, step in zip(states, path, strict=False):
            if previous != status:
                continue
            self.shop.post(
                self.shop.staff(plan.store),
                f"/api/admin/orders/{order_id}/warranty-requests/{request_id}",
                f"demo-activity-warranty-{number:02}-{step}",
                {"previous": previous, "status": step, "note": step_notes[step]},
            )
            status = step
        with Session(self.engine) as db, db.begin():
            row = db.get_one(WarrantyRequest, request_id)
            row.requested_at = asked
            row.updated_at = (asked + gap * len(path)).replace(microsecond=0)
            for line in db.scalars(
                select(OrderHistory).where(
                    OrderHistory.order_id == order_id,
                    OrderHistory.operation.startswith(f"warranty:{request_id}:"),
                )
            ):
                place = states.index(line.operation.rsplit(":", 1)[-1])
                line.recorded_at = (asked + gap * place).replace(microsecond=0)
        return True

    # Support and trade-ins ------------------------------------------------

    def when(self, email: str, days: int, number: int) -> datetime:
        at = moment((self.end - timedelta(days=days)).date(), 9 + number % 8, 5)
        return max(
            at, self.shop.joined[email].replace(microsecond=0) + timedelta(hours=1)
        )

    def chat(self, number: int) -> bool:
        days, ends, question, answer = chats[number]
        email = self.early[number]
        store = store_codes[number % 2]
        at = self.when(email, days, number)

        def client_id(part: str) -> str:
            name = f"demo-activity-chat-{number:02}-{part}"
            return str(uuid5(NAMESPACE_URL, name))

        with Session(self.engine) as db:
            thread = db.scalar(
                select(SupportThread).where(
                    SupportThread.customer_id == self.user(db, email),
                    SupportThread.first_id == UUID(client_id("question")),
                )
            )
            if thread is not None and moved(thread.created_at):
                return False
            closed = thread is not None and thread.closed
        buyer, staff = self.buyer(email), self.shop.staff(store)
        thread_id = self.shop.post(
            buyer,
            "/api/support/threads",
            client_id("question"),
            {"client_id": client_id("question"), "body": question},
        )["id"]
        path = f"/api/support/threads/{thread_id}"
        if ends != "open" and not closed:
            self.shop.post(staff, f"{path}/claim", client_id("claim"), None)
            self.shop.post(
                staff,
                f"{path}/messages",
                client_id("answer"),
                {"client_id": client_id("answer"), "body": answer},
            )
            if ends == "closed":
                self.shop.post(staff, f"{path}/close", client_id("close"), None)
        with Session(self.engine) as db, db.begin():
            db.get_one(SupportThread, UUID(thread_id)).created_at = at
            for message in db.scalars(
                select(SupportMessage).where(SupportMessage.thread_id == thread_id)
            ):
                message.sent_at = at + timedelta(minutes=12 * (message.seq - 1))
        return True

    def trade_in(self, number: int) -> bool:
        days, credit, bike, condition = old_bikes[number]
        email = self.early[number + len(chats)]
        store = store_codes[number % 2]
        at = self.when(email, days, number)
        key = f"demo-activity-trade-in-{number:02}"
        with Session(self.engine) as db:
            row = db.scalar(
                select(TradeIn).where(
                    TradeIn.user_id == self.user(db, email), TradeIn.request_key == key
                )
            )
            if row is not None and moved(row.requested_at):
                return False
        if row is None:
            buyer = self.buyer(email)
            photo = buyer.post(
                "/api/trade-in-photos", headers=self.shop.headers, content=plain_photo()
            )
            assert photo.status_code == 201, photo.text
            view: dict[str, Any] = self.shop.post(
                buyer,
                "/api/trade-ins",
                key,
                {
                    "store_id": self.shop.stores[store],
                    "bike": bike,
                    "condition": condition,
                    "photo_ids": [photo.json()["id"]],
                },
            )
            trade_id, status, revision = (
                UUID(view["id"]),
                view["status"],
                view["revision"],
            )
        else:
            trade_id, status, revision = row.id, row.status, row.revision
        if credit != 0 and status == "requested":
            self.shop.post(
                self.shop.staff(store),
                f"/api/admin/trade-ins/{trade_id}/"
                + ("decline" if credit is None else "quote"),
                key,
                {"revision": revision, "note": "Khung nứt nên cửa hàng không nhận."}
                if credit is None
                else {"revision": revision, "credit_vnd": credit},
            )
        with Session(self.engine) as db, db.begin():
            row = db.get_one(TradeIn, trade_id)
            row.requested_at = at
            row.updated_at = at if credit == 0 else at + timedelta(days=1)
            if row.status == "quoted":
                row.expires_at = row.updated_at + quote_validity
            for photo_row in db.scalars(
                select(ReturnPhoto).where(ReturnPhoto.trade_in_id == trade_id)
            ):
                photo_row.created_at = at - timedelta(minutes=2)
        return True

    # ----------------------------------------------------------------------

    def run(self, workshop: bool) -> tuple[dict[str, int], list[str]]:
        """Counts of what was added, and the keys that a rule of the shop stopped."""
        added = dict.fromkeys(
            (
                "handovers",
                "repairs",
                "repair_payments",
                "warranties",
                "chats",
                "trade_ins",
            ),
            0,
        )
        stuck: list[str] = []
        # Oldest first; a bike sold last week has nothing to repair yet.
        settled = [
            plan
            for plan in self.bikes
            if (sold := self.sold(plan)) and self.end - sold[2] >= settled_in
        ]
        steps: list[tuple[str, Any, tuple[Any, ...]]] = [
            ("handovers", self.check, (plan,)) for plan in self.bikes
        ]
        rounds = [(plan, share) for share in repair_at for plan in settled if workshop]
        repairs = [
            (number, plan, share)
            for number, (plan, share) in enumerate(
                rounds[: scaled_count(repair_count, self.size)], start=1
            )
        ]
        steps += [("repairs", self.repair, details) for details in repairs]
        # The last one is still to be paid.
        steps += [
            ("repair_payments", self.repair_payment, (number, plan))
            for number, plan, _ in repairs[:-1]
        ]
        steps += [
            ("warranties", self.warranty, (number, plan))
            for number, plan in enumerate(settled[: len(warranty_paths)])
        ]
        steps += [("chats", self.chat, (number,)) for number in range(len(chats))]
        # A trade-in needs a photo, and the shop takes none without ImageMagick.
        if shutil.which("magick") or shutil.which("convert"):
            steps += [
                ("trade_ins", self.trade_in, (number,))
                for number in range(len(old_bikes))
            ]
        else:
            print("ImageMagick is missing, so no trade-ins; a rerun with it adds them.")
        for name, step, details in steps:
            try:
                added[name] += step(*details)
            except AssertionError as error:
                place = details[0].key if name == "handovers" else details[0]
                stuck.append(f"{name} {place}: {error}")
        return added, stuck
