import asyncio
import logging
import os
import re
import secrets
import signal
import smtplib
import ssl
from collections.abc import Callable, Iterable
from concurrent.futures import Future
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.errors import HeaderParseError
from email.headerregistry import Address
from email.message import EmailMessage
from email.policy import SMTP, SMTPUTF8
from email.utils import format_datetime, parsedate_to_datetime
from html import escape
from socket import SHUT_RDWR
from threading import Event, Lock, Thread
from time import monotonic
from typing import Literal, Protocol
from urllib.parse import quote, urlsplit
from uuid import UUID, uuid4

import httpx
from sqlalchemy import (
    ColumnElement,
    DateTime,
    Engine,
    Uuid,
    cast,
    delete,
    exists,
    func,
    or_,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from tori.address import ascii_domain, normalize_email, with_dots
from tori.auth import count_attempt, half_hour, token_hash
from tori.availability import variants_in_stock
from tori.models import (
    Appointment,
    Assessment,
    Booking,
    DeliveryTrip,
    FitNotice,
    GroupRide,
    LoginLimit,
    MailProof,
    MailProofToken,
    Order,
    OrderLine,
    OrderUnit,
    OutboxJob,
    Payment,
    Product,
    ProductTranslation,
    PushSubscription,
    RefundUnit,
    RideSignup,
    Shipment,
    StockAlert,
    Store,
    TradeIn,
    User,
    Variant,
)
from tori.models import Session as LoginSession
from tori.notices import Kind, note, push_kinds
from tori.rates import database_time, local_time
from tori.workshop import service_names

proof_lifetime = timedelta(minutes=30)
# A colleague may read the invitation only on the next working day.
invite_lifetime = timedelta(hours=72)
# A notice opens nothing, so it may wait out a slow queue.
notice_lifetime = timedelta(hours=24)
mail_kind = "send_mail_proof"
# Keep the persisted kind and keys used by reminders already in the outbox.
reminder_mail_kind = "remind_test_ride"
workshop_reminder_mail_kind = "remind_workshop"
reminder_mail_kinds = (reminder_mail_kind, workshop_reminder_mail_kind)
stock_mail_kind = "notify_back_in_stock"
ride_mail_kind = "notify_ride"
test_ride_reminder_lead = timedelta(days=1)
max_mail_attempts = 5
mail_send_deadline = 15.0
first_backoff = timedelta(seconds=15)
longest_backoff = timedelta(minutes=5)
longest_retry_after = timedelta(hours=1)
# Mail without a proof has no expiry of its own: stop this long after the first 429.
throttled_mail_lifetime = timedelta(hours=24)
logger = logging.getLogger(__name__)
# Order mail older than this is old news, for example jobs that waited for this code.
order_mail_lifetime = timedelta(hours=24)
type Locale = Literal["vi", "en"]

# The shipment status each mail reports; a later status makes the mail stale.
shipment_mail_status = {
    "notify_shipped": "shipped",
    "notify_shipped_simulated": "shipped",
    "notify_delivered": "delivered",
    "notify_returned": "returned",
}
order_mail_kinds = (
    *shipment_mail_status,
    "invite_pickup",
    "notify_fit_withdrawal",
    "notify_missed",
    "notify_not_delivered",
    "notify_warranty",
)
mail_job_kinds = (
    mail_kind,
    "confirm_order",
    *order_mail_kinds,
    *reminder_mail_kinds,
    stock_mail_kind,
    ride_mail_kind,
)
# Accounts made by `python -m tori.demo --activity`: their mail closes unsent.
demo_activity_domain = "demo-activity.test"
proof_expiry = (
    "Liên kết có hiệu lực trong 30 phút.",
    "This link is valid for 30 minutes.",
)
ignore_request = (
    "Nếu bạn không yêu cầu, hãy bỏ qua email này.",
    "If you didn’t request this, ignore this email.",
)
private_request = (
    ignore_request[0] + " Không chuyển tiếp email này.",
    ignore_request[1] + " Do not forward this email.",
)
account_mail_text: dict[str, tuple[str, str]] = {
    "verify": (
        "Xác nhận email / Verify your email",
        (
            f"Xác nhận email để đặt mật khẩu cho tài khoản Tori.\n{proof_expiry[0]}"
            f"\n\nVerify this email to set your Tori password.\n{proof_expiry[1]}"
        ),
    ),
    "reset": (
        "Đặt lại mật khẩu / Reset your password",
        "\n\n".join(proof_expiry),
    ),
    "access": (
        "Xem đơn hàng không cần tài khoản / View a guest order",
        (
            f"Liên kết này cho phép xem riêng đơn hàng đã yêu cầu.\n{proof_expiry[0]}"
            f"\n\nThis private link opens the order you requested.\n{proof_expiry[1]}"
        ),
    ),
    "claim": (
        "Thêm đơn vào tài khoản / Add order to account",
        (
            "1. Đăng nhập vào tài khoản đã gửi yêu cầu.\n"
            "2. Mở liên kết và xác nhận thêm đơn.\n"
            f"{proof_expiry[0]}\n\n"
            "1. Sign in to the account that made the request.\n"
            "2. Open the link and confirm to add the order.\n"
            f"{proof_expiry[1]}"
        ),
    ),
    "social_signup": (
        "Hoàn tất đăng ký / Finish signing up",
        (
            "Bạn đã bắt đầu đăng ký bằng Google hoặc Facebook.\n"
            "Mở trong trình duyệt bạn đã dùng để đăng ký.\n"
            f"{proof_expiry[0]}\n\n"
            "You started signing up with Google or Facebook.\n"
            "Open in the browser you used to sign up.\n"
            f"{proof_expiry[1]}"
        ),
    ),
    "stock_alert": (
        "Xác nhận yêu cầu báo hàng / Confirm stock alert",
        (
            "Bạn sẽ nhận một email khi sản phẩm có hàng lại.\n"
            "Xác nhận trong 30 phút.\n\n"
            "You’ll get one email when the product is back in stock.\n"
            "Confirm within 30 minutes."
        ),
    ),
    "staff_invite": (
        "Lời mời làm nhân viên Tori / Join the Tori staff",
        (
            "Quản trị viên Tori mời bạn làm nhân viên.\n"
            "Nếu đã có tài khoản với email này, hãy đăng nhập trước.\n"
            "Liên kết dùng một lần trong 72 giờ.\n\n"
            "A Tori administrator invited you to join the staff.\n"
            "If you already have an account with this email, sign in first.\n"
            "This link works once within 72 hours."
        ),
    ),
    "social_existing": (
        "Email đã có tài khoản / Account already exists",
        (
            "Có yêu cầu đăng ký qua Google hoặc Facebook bằng email này.\n"
            "Hãy đăng nhập theo cách bạn vẫn dùng.\n\n"
            "Someone tried to sign up with this email through Google or Facebook.\n"
            "Sign in the way you usually do."
        ),
    ),
    "password_changed": (
        "Đã đổi mật khẩu / Password changed",
        (
            "Các thiết bị khác đã được đăng xuất.\nKhông phải bạn?\n\n"
            "Other devices were signed out.\nWasn’t you?"
        ),
    ),
    "deletion_requested": (
        "Đang chờ xác nhận xóa tài khoản / Account deletion pending",
        (
            "Tài khoản vẫn dùng được cho đến khi cửa hàng xác nhận xóa.\n"
            "Nếu không phải bạn yêu cầu, hãy rút yêu cầu và đổi mật khẩu.\n\n"
            "Your account stays active until the shop confirms deletion.\n"
            "If you didn’t request this, withdraw the request and change your password."
        ),
    ),
}
account_mail_footer = {
    "verify": ignore_request,
    "reset": ignore_request,
    "access": private_request,
    "claim": private_request,
    "social_signup": ignore_request,
    "social_existing": ignore_request,
    "staff_invite": (
        "Nếu bạn không chờ lời mời này, hãy bỏ qua và đừng chuyển tiếp email.",
        "If you weren’t expecting this invitation, ignore it and don’t forward it.",
    ),
    "stock_alert": (
        (
            "Giữ email này để mở lại liên kết và hủy yêu cầu. Bạn không cần tài khoản. "
            "Nếu bạn không yêu cầu, hãy bỏ qua email này. Bạn sẽ không nhận tin báo hàng."
        ),
        (
            "Save this email to reopen the link and cancel. You don’t need an account. "
            "If you didn’t request this, ignore this email and no alert will be sent."
        ),
    ),
}
account_mail_actions = {
    "verify": ("Xác nhận và đặt mật khẩu", "Verify and set password"),
    "reset": ("Đặt mật khẩu mới", "Set new password"),
    "access": ("Mở đơn hàng", "Open order"),
    "claim": ("Tiếp tục thêm đơn", "Continue linking order"),
    "social_signup": ("Xác nhận email", "Confirm email"),
    "social_existing": ("Đăng nhập", "Sign in"),
    "stock_alert": ("Quản lý yêu cầu báo hàng", "Manage stock alert"),
    "staff_invite": ("Xem lời mời", "Review invitation"),
    "password_changed": ("Yêu cầu đặt lại mật khẩu", "Request password reset"),
    "deletion_requested": ("Mở bảo mật tài khoản", "Open account security"),
    "trade_in_answer": ("Xem phản hồi", "Read response"),
    "repair_quote": ("Xem báo giá", "Review quote"),
    "support_reply": ("Mở Hỗ trợ", "Open support"),
}
stock_mail_text: dict[Locale, tuple[str, str]] = {
    "vi": ("Đã có hàng lại · {name}", "Hàng có thể hết. Cửa hàng không giữ hàng."),
    "en": ("Back in stock · {name}", "Stock may sell out. No item is reserved."),
}
# The store's reply stays on the site, where access can be checked.
event_mail_text: dict[str, dict[Locale, tuple[str, str]]] = {
    "trade_in_answer": {
        "vi": ("Phản hồi thu cũ đổi mới", ""),
        "en": ("Trade-in update", ""),
    },
    "repair_quote": {
        "vi": ("Báo giá sửa xe", "Xem báo giá trong lịch hẹn trước khi quyết định."),
        "en": ("Repair quote", "Review the quote in your booking before deciding."),
    },
    "support_reply": {
        "vi": ("Tin nhắn mới từ cửa hàng", ""),
        "en": ("New message from the shop", ""),
    },
}
order_mail_text: dict[str, dict[Locale, tuple[str, str]]] = {
    "notify_warranty": {
        "vi": ("Phản hồi bảo hành", "Xem mục Bảo hành trong đơn hàng."),
        "en": ("Warranty update", "See Warranty in your order."),
    },
    "invite_pickup": {
        "vi": (
            "Hàng đã sẵn sàng để nhận",
            "Chọn hoặc kiểm tra giờ nhận trong đơn hàng.",
        ),
        "en": ("Ready for pickup", "Choose or check your pickup time in the order."),
    },
    "notify_shipped": {
        "vi": ("Một kiện hàng đang được giao", ""),
        "en": ("One parcel is on its way", ""),
    },
    "notify_delivered": {
        "vi": ("Đã giao một kiện hàng", ""),
        "en": ("One parcel delivered", ""),
    },
    "notify_returned": {
        "vi": ("Kiện hàng đã về cửa hàng", "Kiện hàng không giao được."),
        "en": ("Parcel back at the store", "The parcel could not be delivered."),
    },
    "notify_shipped_simulated": {
        "vi": ("Đã gửi kiện hàng", "Không có kiện hàng thật đang được giao."),
        "en": ("Parcel dispatched", "No real parcel is in transit."),
    },
    "notify_delivered_simulated": {
        "vi": ("Đã giao kiện hàng", "Chỉ ghi nhận trong mô phỏng."),
        "en": ("Parcel delivered", "Recorded in the simulation only."),
    },
    "notify_fit_withdrawal": {
        "vi": (
            "Tạm ngừng lắp và sử dụng phụ tùng",
            "Cửa hàng cần kiểm tra lại độ vừa.",
        ),
        "en": (
            "Pause installation and use",
            "The shop needs to recheck compatibility.",
        ),
    },
    "fit_not_accepted": {
        "vi": (
            "Đơn đã dừng · Không thanh toán lại",
            "Đơn chưa được xác nhận. Cửa hàng đã thu hồi xác nhận độ vừa.",
        ),
        "en": (
            "Order stopped · Do not pay again",
            "The order was never confirmed because the fit confirmation was withdrawn.",
        ),
    },
}
view_order = ("Mở đơn hàng", "Open order")
order_status = ("Xem trạng thái đơn", "View order status")
order_mail_actions = {
    "notify_warranty": view_order,
    "invite_pickup": ("Xem giờ nhận hàng", "View pickup times"),
    "notify_shipped": ("Theo dõi đơn hàng", "Track order"),
    "notify_delivered": ("Kiểm tra đơn hàng", "Check order"),
    "notify_shipped_simulated": ("Xem mô phỏng", "View simulation"),
    "notify_delivered_simulated": ("Xem kết quả mô phỏng", "View simulation result"),
    "notify_missed": ("Kiểm tra thông tin giao hàng", "Check delivery details"),
    "notify_not_delivered": order_status,
    "notify_returned": ("Xem chi tiết đơn", "View order details"),
    "notify_fit_withdrawal": view_order,
    "fit_not_accepted": order_status,
}
missed_mail_text: dict[Locale, tuple[str, str]] = {
    "vi": (
        "Sẽ giao lại một lần",
        "Lần giao đầu, chúng tôi không gặp bạn. Hãy kiểm tra địa chỉ và số điện thoại.",
    ),
    "en": (
        "One more delivery attempt",
        "We missed you on the first visit. Check your address and phone number.",
    ),
}
# What follows if nobody takes the parcel on the second attempt.
missed_again = {
    ("vi", "cash"): "Nếu vẫn không gặp, đơn hàng bị hủy và bạn không phải trả tiền.",
    ("vi", "free"): "Nếu vẫn không gặp, kiện hàng về cửa hàng.",
    (
        "vi",
        "card",
    ): "Nếu vẫn không gặp, chúng tôi hoàn tiền hàng khi kiện về, trừ phí giao hàng.",
    (
        "en",
        "cash",
    ): "If we miss you again, the order is cancelled and you have nothing to pay.",
    ("en", "free"): "If we miss you again, the parcel goes back to the store.",
    (
        "en",
        "card",
    ): "If we miss you again, we refund the items once the parcel is back, excluding any delivery fee.",
}
not_delivered_subject: dict[Locale, str] = {
    "vi": "Không giao lại kiện hàng này",
    "en": "No further delivery attempt",
}
not_delivered_why = {
    ("vi", "refuse"): "Kiện hàng đã bị từ chối nhận.",
    ("vi", "absent"): "Chúng tôi đã đến giao mà không gặp bạn.",
    ("en", "refuse"): "The parcel was refused at the door.",
    ("en", "absent"): "We came to deliver and did not meet you.",
}
not_delivered_money = {
    ("vi", "cash"): "Đơn hàng đã bị hủy và bạn không phải trả tiền.",
    ("vi", "free"): "Kiện hàng đang về cửa hàng.",
    ("vi", "card"): (
        "Khi kiện hàng về đến cửa hàng, chúng tôi hoàn lại vào thẻ số tiền bạn đã trả "
        "cho các món trong kiện. Phí giao hàng (nếu có) không được hoàn vì hàng đã được "
        "đi giao."
    ),
    ("en", "cash"): "The order is cancelled and you have nothing to pay.",
    ("en", "free"): "The parcel goes back to the store.",
    ("en", "card"): (
        "Once the parcel is back at the store, we refund what you paid for its items to "
        "your card. Any delivery fee is not refunded, because the delivery was made."
    ),
}
simulated_ride = {"vi": "Mô phỏng · ", "en": "Simulation · "}
goods_refund = {
    "vi": (
        "Chúng tôi hoàn lại vào thẻ số tiền bạn đã trả cho các món trong kiện. "
        "Phí giao hàng (nếu có) không được hoàn vì hàng đã được đi giao. "
    ),
    "en": (
        "We refund what you paid for its items to your card. Any delivery fee is not "
        "refunded, because the delivery was made. "
    ),
}
paths = {
    "verify": "/account/verify",
    "reset": "/account/reset",
    "access": "/account/order-access",
    "claim": "/account/claim",
    "social_signup": "/account/social-confirm",
    "stock_alert": "/account/stock-alert",
    "staff_invite": "/account/staff-invite",
}
# What happened to an account, for an owner who did not do it, and the store's answers.
account_notices = ("password_changed", "deletion_requested", *event_mail_text)
# These mails carry a plain link and no token.
notices = {
    "social_existing": "/account/login",
    "password_changed": "/account/forgot",
    "deletion_requested": "/account/security",
    "trade_in_answer": "/account/trade-in",
    "repair_quote": "/workshop",
    "support_reply": "/support",
}


@dataclass(frozen=True)
class MailMessage:
    recipient: str
    purpose: str
    link: str = field(repr=False)
    subject: str = ""
    body: str = field(default="", repr=False)
    locale: Locale | None = None
    action: tuple[str, str] = ("Mở liên kết", "Open link")
    emphasis_row: int | None = None
    support_note: tuple[str, str] | None = None
    after_action: str = ""


class MailAdapter(Protocol):
    def send(self, message: MailMessage) -> None: ...


class MailRejected(Exception):
    pass


class MailAccessDenied(Exception):
    """Our key is wrong, so every mail would be refused."""


class MailThrottled(Exception):
    def __init__(self, retry_after: timedelta | None = None) -> None:
        self.retry_after = retry_after
        super().__init__("The mail provider is limiting requests")


class MailUnavailable(OSError):
    """The provider took nothing: no connection, or its own failure as the answer."""

    retry_after: timedelta | None = None


class MailOutcomeUnknown(OSError):
    """The SMTP server may have accepted the message."""


class MailSkipped(Exception):
    """No provider should receive a message addressed to this recipient."""


def parse_retry_after(value: str | None) -> timedelta | None:
    if value is None:
        return None
    try:
        delay = (
            timedelta(seconds=int(value))
            if value.isdecimal()
            else parsedate_to_datetime(value) - datetime.now(UTC)
        )
    except (ValueError, TypeError, OverflowError):
        return None
    return delay if timedelta(seconds=1) <= delay <= longest_retry_after else None


def backoff(failures: int) -> timedelta:
    return min(first_backoff * (1 << min(failures, 10)), longest_backoff)


def order_locale(order: Order) -> Locale:
    return order_mail_locale(order) or "vi"


def order_mail_locale(order: Order) -> Locale | None:
    request = order.snapshot.get("request")
    locale = request.get("locale") if isinstance(request, dict) else None
    if locale == "vi":
        return "vi"
    if locale == "en":
        return "en"
    return None


def order_reference(order: Order, locale: Locale | None) -> str:
    label = mail_label(("Mã đơn hàng", "Order code"), locale)
    reference = f"{label}\t{str(order.id)[:8].upper()}"
    placed = getattr(order, "snapshot", {}).get("reserved_at")
    if isinstance(placed, str):
        with suppress(ValueError):
            date = datetime.fromisoformat(placed)
            if date.tzinfo is not None:
                label = mail_label(("Ngày đặt", "Order date"), locale)
                return f"{reference}\n{label}\t{date.astimezone(local_time):%d/%m/%Y}"
    return reference


def deposit_text(
    order: Order, payment: Payment, locale: Locale | None, now: datetime | None = None
) -> str:
    def words(vi: str, en: str) -> str:
        return mail_label((vi, en), locale)

    code = str(order.id)[:8].upper()
    reference = f"{words('Mã đơn hàng', 'Order code')}\t{code}"
    if now is not None and order.deadline <= now:
        return (
            reference
            + "\n"
            + words(
                "Đã hết thời gian giữ hàng. Xem đơn hàng để biết tình trạng mới nhất.",
                "The hold has ended. View your order for the latest status.",
            )
        )

    total, paid, rest = (
        f"{amount:,}".replace(",", "," if locale == "en" else ".") + " ₫"
        for amount in (
            order.total_minor,
            payment.expected_minor,
            order.total_minor - payment.expected_minor,
        )
    )
    until = order.deadline.astimezone(local_time).strftime("%H:%M %d/%m/%Y")
    zone = words("giờ Việt Nam", "Vietnam time")
    refund = words(
        "Bạn được hoàn lại toàn bộ tiền cọc nếu hủy trước khi nhận hàng hoặc không đến kịp.",
        "You get your full deposit back if you cancel before pickup or miss the deadline.",
    )
    return "\n".join(
        (
            reference,
            f"{words('Còn trả tại cửa hàng', 'Due at pickup')}\t{rest}",
            f"{words('Giữ hàng đến', 'Held until')}\t{until} ({zone})",
            f"{words('Tổng đơn hàng', 'Order total')}\t{total}",
            f"{words('Đã đặt cọc', 'Deposit paid')}\t{paid}",
            refund,
        )
    )


def cash_door_text(
    db: Session, order: Order, payment: Payment, locale: Locale | None
) -> str:
    goods = (
        f"{quantity} × {name}"
        for quantity, name in db.execute(
            select(OrderLine.quantity, OrderLine.name)
            .where(OrderLine.order_id == order.id)
            .order_by(OrderLine.name, OrderLine.sku)
        )
    )
    amount = f"{payment.expected_minor:,}".replace(",", "," if locale == "en" else ".")
    due = mail_label(("Tổng tiền gồm phí giao hàng", "Total with delivery"), locale)
    status = mail_label(("Chưa thanh toán", "Unpaid"), locale)
    instruction = mail_label(
        (
            "Hãy trả số tiền này bằng tiền mặt cho người giao khi nhận hàng.",
            "Pay this amount in cash to the courier when your order arrives.",
        ),
        locale,
    )
    return "\n".join(
        (
            f"{due}\t{amount} ₫",
            status,
            instruction,
            order_reference(order, locale),
            *goods,
        )
    )


def confirmation_rows(db: Session, order: Order, locale: Locale | None) -> list[str]:
    thousands, decimal = (",", ".") if locale == "en" else (".", ",")

    def money(amount: int) -> str:
        if order.currency == "USD":
            dollars, cents = divmod(amount, 100)
            whole = f"{dollars:,}".replace(",", thousands)
            return f"{whole}{decimal}{cents:02d} USD"
        return f"{amount:,}".replace(",", thousands) + " ₫"

    rows = order_reference(order, locale).splitlines()
    lines = db.scalars(
        select(OrderLine)
        .where(OrderLine.order_id == order.id)
        .order_by(OrderLine.name, OrderLine.sku)
    )
    for line in lines:
        options = dict.fromkeys((line.size, line.finish, *line.options.values()))
        name = " · ".join(part for part in (line.name, *options) if part)
        unit = f"{line.quantity} × {money(line.unit_minor)}"
        rows.extend((name, f"{unit}\t{money(line.quantity * line.unit_minor)}"))

    quote = order.snapshot.get("quote")
    if isinstance(quote, dict) and quote.get("currency") == order.currency:
        for key, labels, sign in (
            ("fee_minor", ("Phí giao hàng", "Delivery fee"), ""),
            ("discount_minor", ("Giảm giá", "Discount"), "−"),
            ("reward_minor", ("Điểm đã dùng", "Reward credit"), "−"),
            ("trade_in_minor", ("Giá trị thu cũ", "Trade-in credit"), "−"),
        ):
            amount = quote.get(key)
            if type(amount) is int and amount > 0:
                rows.append(f"{mail_label(labels, locale)}\t{sign}{money(amount)}")
    label = mail_label(("Tổng đơn hàng", "Order total"), locale)
    rows.append(f"{label}\t{money(order.total_minor)}")
    return rows


def render_message(message: MailMessage) -> tuple[str, str]:
    origin = mail_origin(message.link)
    action = mail_label(message.action, message.locale)
    contact = " ".join(part for part in mail_support(message) if part)
    body = message.body.replace("\t", ": ")
    text = "\n\n".join(
        part
        for part in (
            "Tori",
            message.subject,
            body,
            f"{action}\n{message.link}",
            message.after_action,
        )
        if part
    )
    return message.subject, f"{text}\n\n{contact}: {origin}/support"


def mail_origin(link: str) -> str:
    if "\\" in link or any(char.isspace() or not char.isprintable() for char in link):
        raise ValueError("Invalid email destination")
    parsed = urlsplit(link)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
    ):
        raise ValueError("Invalid email destination")
    _ = parsed.port  # Reject malformed or out-of-range ports before delivery.
    return f"{parsed.scheme}://{parsed.netloc}"


def mail_label(labels: tuple[str, str], locale: Locale | None) -> str:
    if locale is None:
        return " / ".join(labels)
    return labels[locale == "en"]


def mail_languages(texts: tuple[str, str], locale: Locale | None) -> str:
    if locale is None:
        return "\n\n".join(filter(None, texts))
    return texts[locale == "en"]


def mail_support(message: MailMessage) -> tuple[str, str]:
    return message.support_note or (
        "",
        mail_label(("Liên hệ cửa hàng", "Contact the shop"), message.locale),
    )


def render_mail_html(message: MailMessage) -> str:
    origin = escape(mail_origin(message.link))
    link = escape(message.link)
    locale = message.locale or "vi"

    def label(text: str) -> str:
        if message.locale is None and " / " in text:
            vi, en = text.split(" / ", 1)
            return f'{escape(vi)} / <span lang="en">{escape(en)}</span>'
        return escape(text)

    def paragraph(block: str, language: str, emphasis_row: int | None) -> str:
        rows = []
        for index, line in enumerate(block.splitlines()):
            name, separator, value = line.partition("\t")
            if separator:
                emphasis = "font-size:1.25em;" if index == emphasis_row else ""
                rows.append(
                    '<tr><td class="fact" style="padding:6px 12px 6px 0">'
                    f'{label(name)}</td><td class="amount" align="right" '
                    f'style="padding:6px 0;{emphasis}font-weight:700">{label(value)}</td></tr>'
                )
            else:
                rows.append(
                    f'<tr><td colspan="2" style="padding:6px 0">{label(line)}</td></tr>'
                )
        return (
            f'<table role="presentation" width="100%" lang="{language}">'
            + "".join(rows)
            + "</table>"
        )

    def content(text: str, emphasis_row: int | None = None) -> str:
        blocks = text.split("\n\n")
        bilingual = message.locale is None and len(blocks) == 2
        return "".join(
            paragraph(block, "en" if bilingual and index == 1 else locale, emphasis_row)
            for index, block in enumerate(blocks)
            if block
        )

    body = content(message.body, message.emphasis_row)
    after_action = content(message.after_action)
    action = label(mail_label(message.action, message.locale))
    support_note, contact = mail_support(message)
    support = f"{label(support_note)}<br>" if support_note else ""
    support += f'<a href="{origin}/support" style="color:inherit">{label(contact)}</a>'
    return f'''<!doctype html>
<html lang="{locale}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<meta name="supported-color-schemes" content="light dark">
<style>
  :root {{ color-scheme: light dark; supported-color-schemes: light dark; }}
  a:focus-visible {{ outline: 2px solid currentColor; outline-offset: 4px; }}
  @media (max-width: 480px) {{
    .mail-pad {{ padding: 20px 16px !important; }}
    .mail-action {{ display: block !important; text-align: center; }}
    .fact, .amount {{ display: block; text-align: start; }}
    .fact {{ padding-bottom: 0 !important; }}
  }}
  @media (prefers-color-scheme: dark) {{
    .mail-bg {{ background-color: #171c20 !important; }}
    .mail-panel {{ background-color: #222a30 !important; color: #f5f8f9 !important; }}
    .mail-action {{ background-color: #d5e67d !important; color: #252c0b !important; }}
    .mail-muted, .mail-muted a {{ color: #c2cdd2 !important; }}
  }}
</style></head>
<body class="mail-bg" style="margin:0;background-color:#f6f8f9">
<table role="presentation" width="100%" style="border-collapse:collapse">
<tr><td align="center" style="padding:24px 16px">
<!--[if mso]><table role="presentation" width="600"><tr><td><![endif]-->
<table role="presentation" width="100%" class="mail-panel" style="max-width:600px;
 background-color:#fff;color:#20282d;border-radius:16px;text-align:left;
 font:1rem/1.5 'Be Vietnam Pro',Arial,sans-serif;overflow-wrap:anywhere">
<tr><td class="mail-pad" style="padding:28px">
<p style="margin:0 0 12px;font-weight:800">
<img src="{origin}/favicon.ico" width="24" height="24" alt="" referrerpolicy="no-referrer"
 style="vertical-align:middle"> Tori</p>
<h1 style="margin:0 0 12px;font:800 1.375rem/1.32 Manrope,Arial,sans-serif">{label(message.subject)}</h1>
{body}
<p style="margin:20px 0 8px"><a class="mail-action" href="{link}"
 style="display:inline-block;padding:12px 20px;border-radius:24px;line-height:24px;
 background-color:#50591b;color:#fff;font-weight:700;text-decoration:none">{action}</a></p>
<p class="mail-muted" style="margin:0;color:#4f5c63;font-size:.875rem;word-break:break-all">{link}</p>
{after_action}
<p class="mail-muted" style="margin:20px 0 0;padding-top:12px;border-top:1px solid #87949a;
 color:#4f5c63;font-size:.875rem">{support}</p>
</td></tr></table>
<!--[if mso]></td></tr></table><![endif]-->
</td></tr></table></body></html>'''


def suppressed_recipient(email: str) -> bool:
    domain = with_dots(email).rpartition("@")[2].rstrip(".")
    try:
        dns = ascii_domain(domain)
    except UnicodeError:
        return False
    reserved = (
        "test",
        "example",
        "invalid",
        "localhost",
        "example.com",
        "example.net",
        "example.org",
    )
    return any(dns == suffix or dns.endswith("." + suffix) for suffix in reserved)


def smtp_address(raw: str) -> Address:
    local, separator, domain = with_dots(raw).rpartition("@")
    if not separator or not raw.isprintable() or valid_email_address(raw) is None:
        raise ValueError("Invalid SMTP mailbox")
    dns = ascii_domain(domain)
    ascii_local = re.sub(r"[^\x00-\x7f]", "a", local)
    try:
        parsed = Address(addr_spec=f"{ascii_local}@{dns}")
    except HeaderParseError:
        raise ValueError("Invalid SMTP mailbox") from None
    if parsed.username != ascii_local or parsed.domain != dns:
        raise ValueError("Invalid SMTP mailbox")
    return Address(username=local, domain=dns)


def smtp_reply(
    reply: tuple[int, bytes | str], expected: tuple[int, ...], *, provider: bool = False
) -> None:
    code, detail = reply
    if code in expected:
        return
    if isinstance(detail, bytes):
        detail = detail.decode("ascii", "replace")
    if "5.4.5" in detail.split():
        raise MailThrottled(timedelta(minutes=5))
    if code in (421, 450, 452):
        raise MailThrottled(timedelta(minutes=1))
    if 400 <= code < 500:
        raise MailUnavailable(f"SMTP temporary refusal ({code})")
    if 500 <= code < 600:
        if provider:
            raise MailAccessDenied(
                "SMTP sender or connection refused. Check TORI_SMTP settings"
            )
        raise MailRejected(f"SMTP permanent refusal ({code})")
    raise OSError("Unexpected SMTP reply")


@dataclass(frozen=True)
class SmtpSender:
    host: str
    port: int
    user: str = field(repr=False)
    password: str = field(repr=False)
    sender: Address
    per_minute: int = 10
    per_day: int = 100

    @classmethod
    def from_env(cls) -> "SmtpSender | None":
        names = ("HOST", "PORT", "USER", "PASSWORD", "FROM")
        host, port, user, password, sender = (
            os.environ.get(f"TORI_SMTP_{key}", "") for key in names
        )
        if not any(value.strip() for value in (host, port, user, password, sender)):
            return None
        if not all(value.strip() for value in (host, port, user, password, sender)):
            raise ValueError(
                "Set all five SMTP settings: "
                + ", ".join(f"TORI_SMTP_{key}" for key in names)
            )
        try:
            port_number = int(port)
            if (
                not 1 <= port_number <= 65535
                or any(c.isspace() or not c.isprintable() for c in host)
                or not all(v.isascii() and v.isprintable() for v in (user, password))
            ):
                raise ValueError
        except ValueError:
            raise ValueError(
                "Invalid SMTP host, port or credentials. Check TORI_SMTP settings"
            ) from None
        try:
            address = smtp_address(sender)
        except ValueError:
            raise ValueError("TORI_SMTP_FROM must be one valid email address") from None
        limits = []
        for key, default in (("PER_MINUTE", "10"), ("PER_DAY", "100")):
            try:
                limit = int(os.environ.get(f"TORI_SMTP_{key}", default))
                if not 1 <= limit <= 2**31 - 1:
                    raise ValueError
            except ValueError:
                raise ValueError(
                    f"TORI_SMTP_{key} must be a positive integer"
                ) from None
            limits.append(limit)
        return cls(host, port_number, user, password, address, *limits)

    def send(
        self, message: MailMessage, *, mark_submitting: Callable[[], None] | None = None
    ) -> None:
        deadline = monotonic() + mail_send_deadline
        result: Future[None] = Future()
        phase = Lock()
        submitting = False
        connection: smtplib.SMTP | None = None

        def connected(server: smtplib.SMTP) -> None:
            nonlocal connection
            with phase:
                if monotonic() >= deadline:
                    raise MailUnavailable("SMTP send deadline exceeded")
                connection = server

        def begin_submission() -> None:
            nonlocal submitting
            if monotonic() >= deadline:
                raise MailUnavailable("SMTP send deadline exceeded")
            if mark_submitting is not None:
                mark_submitting()
            with phase:
                if monotonic() >= deadline:
                    raise MailUnavailable("SMTP send deadline exceeded")
                submitting = True

        def send() -> None:
            try:
                self._send(message, connected, begin_submission)
            except BaseException as error:  # noqa: BLE001 - propagate to the waiting caller
                result.set_exception(error)
            else:
                result.set_result(None)

        # Socket timeouts alone cannot bound DNS or a server that trickles replies.
        Thread(target=send, daemon=True).start()
        try:
            result.result(timeout=max(0, deadline - monotonic()))
        except TimeoutError:
            with phase:
                sock = connection.sock if connection is not None else None
                if sock is not None:
                    with suppress(OSError):
                        sock.shutdown(SHUT_RDWR)
                if submitting:
                    raise MailOutcomeUnknown("SMTP send deadline exceeded") from None
            raise MailUnavailable("SMTP send deadline exceeded") from None

    def _send(
        self,
        message: MailMessage,
        connected: Callable[[smtplib.SMTP], None],
        begin_submission: Callable[[], None],
    ) -> None:
        check_recipient(message.recipient, message.purpose, self)
        try:
            recipient = smtp_address(message.recipient)
            if message.subject and not message.subject.isprintable():
                raise ValueError
            mail = EmailMessage()
            mail["From"] = Address("Tori", self.sender.username, self.sender.domain)
            mail["To"] = recipient
            mail["Subject"] = message.subject
            mail["Date"] = format_datetime(datetime.now(UTC))
            _, plain = render_message(message)
            mail.set_content(plain, cte="quoted-printable")
            mail.add_alternative(
                render_mail_html(message),
                subtype="html",
                cte="quoted-printable",
            )
        except ValueError:
            raise MailRejected("Invalid SMTP message") from None
        sender, target = self.sender.addr_spec, recipient.addr_spec
        international = not (sender + target).isascii()
        data = mail.as_bytes(policy=SMTPUTF8 if international else SMTP)
        context = ssl.create_default_context()
        connection: smtplib.SMTP | None = None
        submitting = False
        try:
            if self.port == 465:
                connection = smtplib.SMTP_SSL(
                    self.host, self.port, timeout=5, context=context
                )
            else:
                connection = smtplib.SMTP(self.host, self.port, timeout=5)
            connected(connection)
            if self.port != 465:
                connection.starttls(context=context)
            smtp_reply(connection.ehlo(), (250,), provider=True)
            connection.login(self.user, self.password)
            if international and not connection.has_extn("smtputf8"):
                raise MailRejected("SMTP provider does not support this address")
            options = ("SMTPUTF8", "BODY=8BITMIME") if international else ()
            smtp_reply(connection.mail(sender, options), (250,), provider=True)
            smtp_reply(connection.rcpt(target), (250, 251, 252))
            smtp_reply(connection.docmd("DATA"), (354,))
            wire = re.sub(rb"(?m)^\.", b"..", data)
            begin_submission()
            submitting = True
            connection.send(
                wire + (b"" if wire.endswith(b"\r\n") else b"\r\n") + b".\r\n"
            )
            smtp_reply(connection.getreply(), (250,))
        except (ssl.SSLCertVerificationError, smtplib.SMTPNotSupportedError):
            raise MailAccessDenied(
                "SMTP TLS or authentication unavailable. Check TORI_SMTP settings"
            ) from None
        except smtplib.SMTPResponseException as error:
            if submitting:
                raise MailOutcomeUnknown("SMTP delivery outcome unknown") from None
            smtp_reply((error.smtp_code, error.smtp_error), (), provider=True)
        except MailUnavailable:
            raise
        except OSError:
            if submitting:
                raise MailOutcomeUnknown("SMTP delivery outcome unknown") from None
            raise MailUnavailable("SMTP connection unavailable") from None
        finally:
            if connection is not None:
                with suppress(OSError):
                    connection.close()


@dataclass(frozen=True)
class MailtrapSandbox:
    api_token: str = field(repr=False)
    sandbox_id: str
    base_url: str = "https://sandbox.api.mailtrap.io"

    @classmethod
    def from_env(cls) -> "MailtrapSandbox":
        api_token = os.environ.get("MAILTRAP_API_TOKEN", "").strip()
        sandbox_id = os.environ.get("MAILTRAP_SANDBOX_ID", "").strip()
        if not api_token or not sandbox_id:
            raise ValueError("Set MAILTRAP_API_TOKEN and MAILTRAP_SANDBOX_ID")
        if not sandbox_id.isascii() or not sandbox_id.isdecimal():
            raise ValueError("MAILTRAP_SANDBOX_ID must be numeric")
        return cls(api_token, sandbox_id)

    def send(self, message: MailMessage) -> None:
        check_recipient(message.recipient, message.purpose, self)
        loop = asyncio.new_event_loop()
        try:
            status, retry_after = loop.run_until_complete(self._send(message))
        except (httpx.ConnectError, httpx.ConnectTimeout):
            raise MailUnavailable("Mailtrap cannot be reached") from None
        except (httpx.RequestError, TimeoutError):
            raise OSError("Mailtrap request failed") from None
        finally:
            loop.close()
        if status in (401, 403):
            raise MailAccessDenied(
                f"Mailtrap refused access ({status}). "
                "Check MAILTRAP_API_TOKEN and MAILTRAP_SANDBOX_ID"
            )
        if status == 429:
            raise MailThrottled(parse_retry_after(retry_after))
        if status >= 500:
            raise MailUnavailable("Mailtrap is temporarily unavailable")
        if not 200 <= status < 300:
            raise MailRejected("Mailtrap rejected the email")

    async def _send(self, message: MailMessage) -> tuple[int, str | None]:
        try:
            title, text = render_message(message)
            html = render_mail_html(message)
        except ValueError:
            raise MailRejected("Invalid email destination") from None
        async with (
            asyncio.timeout(mail_send_deadline),
            httpx.AsyncClient(timeout=5.0, follow_redirects=False) as client,
            client.stream(
                "POST",
                f"{self.base_url}/api/send/{self.sandbox_id}",
                headers={"Authorization": f"Bearer {self.api_token}"},
                json={
                    "from": {"email": "tori@example.com"},
                    "to": [{"email": message.recipient}],
                    "subject": title,
                    "text": text,
                    "html": html,
                },
            ) as response,
        ):
            return response.status_code, response.headers.get("Retry-After")


@dataclass
class FakeMailtrap:
    messages: list[MailMessage] = field(default_factory=list)

    def send(self, message: MailMessage) -> None:
        self.messages.append(message)


# Per half hour (or the window given) and recipient, over every address: one inbox
# cannot be flooded.
mails_per_recipient = 3


def recipient_allowed(
    db: Session, email: str, kind: str = "mail", window: datetime | None = None
) -> bool:
    """Counts one mail to email; callers still answer as if it was sent.

    Reset links pass kind="reset": other mails then cannot use up the owner's
    way back into an account that guesses have locked. Links to an order pass
    kind="access": sign-up mails cannot use up those either.
    """
    local, _, domain = normalize_email(email).rpartition("@")
    # One inbox for every +tag and domain spelling: the mail still goes to the
    # address as given.
    local, domain = local.partition("+")[0], ascii_domain(domain)
    if domain in ("gmail.com", "googlemail.com"):
        # Gmail ignores dots and has two names; only the key changes.
        local, domain = local.replace(".", ""), "gmail.com"
    inbox = f"{local}@{domain}"
    key = f"{kind}:{token_hash(inbox).hex()}"
    return count_attempt(db, key, window or half_hour()) <= mails_per_recipient


def queue_proof(
    db: Session,
    purpose: str,
    email: str,
    *,
    user_id: UUID | None = None,
    order_id: UUID | None = None,
    variant_id: int | None = None,
    locale: Locale | None = None,
    path: str | None = None,
    trade_in_id: UUID | None = None,
) -> UUID:
    proof_id = uuid4()
    db.add(
        MailProof(
            id=proof_id,
            purpose=purpose,
            email=normalize_email(email),
            user_id=user_id,
            order_id=order_id,
            variant_id=variant_id,
            expires_at=func.clock_timestamp()
            + (
                notice_lifetime
                if purpose in account_notices
                else invite_lifetime
                if purpose == "staff_invite"
                else proof_lifetime
            ),
        )
    )
    db.add(
        OutboxJob(
            operation_key=f"{mail_kind}:{proof_id}",
            kind=mail_kind,
            order_id=order_id,
            payload={
                "proof_id": str(proof_id),
                **({"locale": locale} if locale else {}),
                **({"path": path} if path else {}),
                **({"trade_in_id": str(trade_in_id)} if trade_in_id else {}),
            },
        )
    )
    return proof_id


def valid_email_address(raw: str) -> str | None:
    email = normalize_email(raw)
    local, separator, domain = email.partition("@")
    if (
        len(email) > 254
        or not local
        or not separator
        or '"' in local
        or "@" in domain
        or "." not in domain
        or domain.endswith(".")
        or any(
            character.isspace() or not character.isprintable() for character in email
        )
    ):
        return None
    try:
        dns_domain = ascii_domain(domain)
    except UnicodeError:
        return None
    if dns_domain.endswith("."):
        return None
    return email


def visit_reminder_key(booking_id: UUID, revision: int) -> str:
    return f"{reminder_mail_kind}:{booking_id}:{revision}"


def visit_reminder_recipient(db: Session, booking: Booking) -> str | None:
    if booking.order_id is not None:
        order = db.get(Order, booking.order_id)
        if order is None or order.state != "kept":
            return None
        contact = order.snapshot.get("contact")
        address = contact.get("email") if isinstance(contact, dict) else None
    else:
        assessment = db.get(Assessment, booking.id)
        if assessment is None:
            return None
        user = db.get(User, assessment.principal)
        if user is not None and not user.active:
            return None
        contact = assessment.request_data.get("contact")
        address = (
            contact
            if isinstance(contact, str) and "@" in contact
            else user.email
            if user is not None
            else None
        )
    email = valid_email_address(address) if isinstance(address, str) else None
    return email


def queue_visit_reminder(
    db: Session, booking: Booking, now: datetime, *, replaces_unsent: bool = False
) -> datetime | None:
    if booking.state != "booked" or booking.starts_at <= now:
        return None
    email = visit_reminder_recipient(db, booking)
    if email is None or is_demo_activity(email):
        return None
    key = visit_reminder_key(booking.id, booking.revision)
    existing = db.get(OutboxJob, key)
    if existing is not None:
        return (
            existing.next_run_at if existing.status in ("pending", "leased") else None
        )
    if db.scalar(
        select(
            exists().where(
                OutboxJob.kind.in_(reminder_mail_kinds),
                OutboxJob.payload["booking_id"].astext == str(booking.id),
                OutboxJob.status.in_(("done", "unknown")),
                OutboxJob.lease_generation > 0,
            )
        )
    ):
        return None
    # One that takes the place of an unsent reminder was counted with that one.
    if not replaces_unsent and not recipient_allowed(db, email, "test_ride"):
        logger.warning(
            "Visit reminder dropped by the inbox cap: booking=%s", booking.id
        )
        return None
    run_at = max(
        now, booking.starts_at.astimezone(local_time) - test_ride_reminder_lead
    )
    payload = {
        "booking_id": str(booking.id),
        "revision": booking.revision,
        "starts_at": booking.starts_at.astimezone(UTC).isoformat(),
    }
    db.execute(
        insert(OutboxJob)
        .values(
            operation_key=key,
            kind=(
                reminder_mail_kind
                if booking.service_code == "test-ride"
                else workshop_reminder_mail_kind
            ),
            order_id=booking.order_id,
            payload=payload,
            next_run_at=run_at,
        )
        .on_conflict_do_nothing(index_elements=[OutboxJob.operation_key])
    )
    return run_at


def cancel_visit_reminders(db: Session, booking_ids: UUID | Iterable[UUID]) -> int:
    """Cancel obsolete jobs and return how many were still pending."""
    ids = (
        [str(booking_ids)]
        if isinstance(booking_ids, UUID)
        else [str(uid) for uid in booking_ids]
    )
    if not ids:
        return 0
    jobs = list(
        db.scalars(
            select(OutboxJob)
            .where(
                OutboxJob.kind.in_(reminder_mail_kinds),
                OutboxJob.payload["booking_id"].astext.in_(ids),
                OutboxJob.status.in_(("pending", "leased")),
            )
            .order_by(OutboxJob.operation_key)
            .with_for_update()
        )
    )
    unsent = sum(job.status == "pending" for job in jobs)
    for job in jobs:
        submitted = job.status == "leased" and job.payload.get("smtp_attempt")
        job.status = "unknown" if submitted else "cancelled"
        job.lease_until = None
    return unsent


def visit_reminder_message(
    db: Session, job: OutboxJob, origin: str
) -> MailMessage | None:
    booking_id = UUID(job.payload["booking_id"])
    booking = db.get(Booking, booking_id)
    now = db.scalars(select(func.clock_timestamp())).one()
    if booking is None or booking.state != "booked" or booking.starts_at <= now:
        return None
    if booking.revision != job.payload.get("revision"):
        return None
    expected_start = datetime.fromisoformat(job.payload["starts_at"])
    if booking.starts_at != expected_start:
        return None
    email = visit_reminder_recipient(db, booking)
    if email is None:
        return None
    store = db.get(Store, booking.store_id)
    if store is None:
        return None
    start_local = booking.starts_at.astimezone(local_time)
    end_local = booking.ends_at.astimezone(local_time)
    end = (
        f"{end_local:%H:%M}"
        if end_local.date() == start_local.date()
        else f"{end_local:%d/%m/%Y %H:%M}"
    )
    when = (
        "Giờ hẹn (giờ Việt Nam) / Appointment time (Vietnam time)\t"
        f"{start_local:%d/%m/%Y} · {start_local:%H:%M}–{end}"
    )
    store_name = store.name_vi
    if store.name_en != store_name:
        store_name += f" / {store.name_en}"
    where = f"Cửa hàng / Store\t{store_name}"
    assessment = db.get(Assessment, booking.id) if booking.order_id is None else None
    guest = assessment is not None and db.get(User, assessment.principal) is None
    link = f"{origin}/workshop/bookings/{booking.id}"
    after_action = ""
    if booking.service_code == "test-ride":
        subject = "Nhắc lịch thử xe / Test ride reminder"
        detail = test_ride_bicycle(booking)
        action = ("Quản lý lịch thử xe", "Manage test ride")
        after_action = "Bạn có thể đổi giờ hoặc hủy trong lịch hẹn. / You can reschedule or cancel in your booking."
    else:
        names = service_names(db, booking)
        subject = (
            "Lịch hẹn tại xưởng / Workshop appointment"
            if guest
            else "Nhắc lịch hẹn tại xưởng / Workshop reminder"
        )
        detail = f"Dịch vụ / Service\t{names['name_vi']} / {names['name_en']}"
        action = ("Xem lịch hẹn", "View booking")
    body = f"{when}\n{detail}\n{where}"
    support_note = None
    if guest:
        body += "\nMở bằng trình duyệt đã dùng để đặt lịch. / Open in the browser you booked with."
        support_note = (
            (
                "Dùng thiết bị khác? Cửa hàng có thể giúp bạn đổi giờ hoặc hủy lịch. / "
                "On another device? The shop can help you reschedule or cancel."
            ),
            "Nhắn cửa hàng / Message the store",
        )
    return MailMessage(
        email,
        job.kind,
        link,
        subject,
        body,
        action=action,
        emphasis_row=0,
        support_note=support_note,
        after_action=after_action,
    )


def test_ride_bicycle(booking: Booking) -> str:
    visit = booking.policy.get("visit") or {}
    bike_vi = (
        visit.get("name_vi") or visit.get("name") or visit.get("sku") or "xe đạp Tori"
    )
    bike_en = (
        visit.get("name_en")
        or visit.get("name")
        or visit.get("sku")
        or "a Tori bicycle"
    )
    size = visit.get("size") or ""
    finish = visit.get("finish") or ""
    detail_vi = ", ".join(
        part for part in (f"cỡ {size}" if size else "", finish) if part
    )
    detail_en = ", ".join(
        part for part in (f"size {size}" if size else "", finish) if part
    )
    label_vi = f"{bike_vi} ({detail_vi})" if detail_vi else bike_vi
    label_en = f"{bike_en} ({detail_en})" if detail_en else bike_en
    bicycle = label_vi if label_vi == label_en else f"{label_vi} / {label_en}"
    return f"Xe đạp / Bicycle\t{bicycle}"


def queue_ride_mails(db: Session, ride: GroupRide) -> None:
    """Tell who signed up. The mail is written when it is sent, from the ride as it is
    then, so an unsent one also carries the newest change."""
    unsent = set(
        db.scalars(
            select(OutboxJob.payload["user_id"].astext)
            .where(
                OutboxJob.kind == ride_mail_kind,
                OutboxJob.payload["ride_id"].astext == str(ride.id),
                OutboxJob.status == "pending",
                # A superseded one only waits for a retry that sends nothing.
                ~OutboxJob.payload.has_key("superseded"),
            )
            .with_for_update()
        )
    )
    # Changes never use up the mail an address needs to hear that a ride is off.
    cap = "ride_cancelled" if ride.cancel_reason else "ride_changed"
    people = db.execute(
        select(User.id, User.email)
        .join(RideSignup)
        .where(RideSignup.ride_id == ride.id, User.active)
        .order_by(User.id)
    )
    for user_id, email in people.all():
        if str(user_id) in unsent:
            continue
        if not recipient_allowed(db, email, cap):
            logger.warning("Ride mail dropped by the inbox cap: ride=%s", ride.id)
            continue
        # The new mail says it all: an older one sent again would only repeat it.
        db.execute(
            update(OutboxJob)
            .where(
                OutboxJob.kind == ride_mail_kind,
                OutboxJob.payload["ride_id"].astext == str(ride.id),
                OutboxJob.payload["user_id"].astext == str(user_id),
            )
            .values(payload=OutboxJob.payload.concat({"superseded": True}))
            .execution_options(synchronize_session=False)
        )
        db.add(
            OutboxJob(
                operation_key=f"{ride_mail_kind}:{uuid4()}",
                kind=ride_mail_kind,
                payload={"ride_id": str(ride.id), "user_id": str(user_id)},
            )
        )


def ride_message(db: Session, job: OutboxJob, origin: str) -> MailMessage | None:
    if job.payload.get("superseded"):
        return None
    ride_id, user_id = UUID(job.payload["ride_id"]), UUID(job.payload["user_id"])
    ride = db.get(GroupRide, ride_id)
    user = db.get(User, user_id)
    if (
        ride is None
        or ride.starts_at <= db.scalars(select(func.clock_timestamp())).one()
        or db.get(RideSignup, (ride_id, user_id)) is None
        or user is None
        or not user.active
    ):
        return None
    store = db.get_one(Store, ride.store_id)
    when = f"{ride.starts_at.astimezone(local_time):%H:%M %d/%m/%Y}"
    ride_name = ride.name_vi
    if ride.name_en != ride_name:
        ride_name += f" / {ride.name_en}"
    store_name = store.name_vi
    if store.name_en != store_name:
        store_name += f" / {store.name_en}"
    rows = [ride_name]
    if ride.cancel_reason is not None:
        subject = "Đã hủy chuyến đạp xe chung / Group ride cancelled"
        if ride.cancel_reason:
            rows.append(f"Lý do / Reason\t{ride.cancel_reason}")
        time_label = "Giờ đã hẹn (giờ Việt Nam) / Scheduled departure (Vietnam time)"
    else:
        subject = "Thay đổi lịch đạp xe chung / Group ride updated"
        time_label = "Giờ xuất phát (giờ Việt Nam) / Departure (Vietnam time)"
    rows.extend(
        (f"{time_label}\t{when}", f"Nơi xuất phát / Starting point\t{store_name}")
    )
    if ride.cancel_reason is None:
        rows.append(
            "Nếu bạn không đi được, hãy hủy đăng ký trước giờ xuất phát. / "
            "If you cannot come, cancel your signup before departure."
        )
    return MailMessage(
        user.email,
        ride_mail_kind,
        f"{origin}/rides",
        subject,
        "\n".join(rows),
        action=("Xem các chuyến đạp xe", "View group rides"),
    )


def notify_account(
    db: Session,
    purpose: Kind,
    user: User,
    *,
    reference: UUID | None = None,
    path: str | None = None,
    trade_in_id: UUID | None = None,
) -> None:
    """Tell an account that the store answered, in the language of its newest order."""
    # Imported late: account_export reaches this module through order_access.
    from tori.account_export import owned_orders

    placed_at = cast(Order.snapshot["reserved_at"].astext, DateTime(timezone=True))
    newest = db.scalar(
        select(Order)
        .where(Order.id.in_(owned_orders(user)))
        .order_by(placed_at.desc().nulls_last(), Order.id)
        .limit(1)
    )
    # No user_id: its foreign key would wait for the customer, who may be waiting for
    # the row that the store holds. A deletion finds the proof by its address.
    locale = order_locale(newest) if newest else None
    queue_proof(
        db, purpose, user.email, locale=locale, path=path, trade_in_id=trade_in_id
    )
    note(db, user.id, purpose, reference or trade_in_id)


def queue_stock_mail(engine: Engine) -> bool:
    """Queue the mail of one request whose version can be bought again.

    Asks the stock itself, so no way for goods to come back can be forgotten.
    """
    with Session(engine) as db, db.begin():
        alert = db.scalar(
            select(StockAlert)
            .where(
                ~StockAlert.queued,
                or_(
                    StockAlert.wait_until.is_(None),
                    StockAlert.wait_until <= func.clock_timestamp(),
                ),
                StockAlert.variant_id.in_(variants_in_stock()),
            )
            .order_by(StockAlert.created_at, StockAlert.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if alert is None:
            return False
        alert.queued = True
        db.add(
            OutboxJob(
                operation_key=f"{stock_mail_kind}:{uuid4()}",
                kind=stock_mail_kind,
                payload={"alert_id": str(alert.id)},
            )
        )
    return True


def stock_message(db: Session, job: OutboxJob, origin: str) -> MailMessage | None:
    # Whoever ends a request deletes its proof, so that is the row to lock.
    alert = db.scalar(
        select(StockAlert)
        .join(MailProof, MailProof.id == StockAlert.proof_id)
        .where(StockAlert.id == UUID(job.payload["alert_id"]))
        .with_for_update(of=MailProof)
    )
    if alert is None:
        return None
    found = db.execute(
        select(Product, Variant, ProductTranslation.name)
        .join(Variant, Variant.product_id == Product.id)
        .join(ProductTranslation, ProductTranslation.product_id == Product.id)
        .where(
            Variant.id == alert.variant_id,
            Variant.id.in_(variants_in_stock()),
            ProductTranslation.locale == alert.locale,
        )
    ).one_or_none()
    if found is None:
        if job.lease_generation > uncounted_sends(job):
            # An earlier try got no clear answer, and one mail is all they asked for.
            end_stock_alerts(db, StockAlert.id == alert.id)
        else:
            # Sold out or hidden again: the request waits for the next time.
            alert.queued = False
        return None
    # Counted here, once per mail: a request that sold out again uses nothing up.
    window = half_hour()
    if job.lease_generation == 0 and not recipient_allowed(
        db, alert.email, "stock_alert"
    ):
        alert.queued = False
        alert.wait_until = window + timedelta(minutes=30)
        return None
    product, variant, name = found
    options = ", ".join(variant.options.values())
    locale: Locale = "en" if alert.locale == "en" else "vi"
    subject, body = stock_mail_text[locale]
    if options:
        body = f"{name} ({options})\n{body}"
    return MailMessage(
        alert.email,
        stock_mail_kind,
        origin + product_path(product, variant),
        subject.format(name=name),
        body,
        locale,
        ("Xem sản phẩm", "View product"),
        after_action=mail_label(
            ("Mỗi yêu cầu chỉ gửi một email.", "You get one email per request."), locale
        ),
    )


def product_path(product: Product, variant: Variant) -> str:
    section = "bikes" if product.kind == "bike" else "gear"
    return f"/{section}/{quote(product.slug)}?sku={quote(variant.sku)}"


def end_stock_alerts(db: Session, which: ColumnElement[bool]) -> None:
    """The proof goes, and with it the request and its links."""
    ended = select(StockAlert.proof_id).where(which)
    db.execute(delete(MailProof).where(MailProof.id.in_(ended)))


def close_stock_alert(db: Session, job: OutboxJob) -> None:
    """Also after a failure: that mail may have arrived, and one is all they asked for."""
    if job.kind == stock_mail_kind and job.status in (
        "done",
        "failed",
        "skipped",
        "unknown",
    ):
        end_stock_alerts(db, StockAlert.id == UUID(job.payload["alert_id"]))


def pause_smtp(db: Session, until: datetime) -> None:
    pause = insert(LoginLimit).values(
        client="smtp:pause", window_start=until, attempts=0
    )
    db.execute(
        pause.on_conflict_do_update(
            index_elements=[LoginLimit.client],
            set_={"window_start": func.greatest(LoginLimit.window_start, until)},
        )
    )


def smtp_quota(
    db: Session, adapter: SmtpSender
) -> tuple[tuple[str, datetime], ...] | None:
    now = db.scalars(select(func.clock_timestamp())).one().astimezone(UTC)
    minute = now.replace(second=0, microsecond=0)
    hour = minute.replace(minute=0)
    pause = db.get(LoginLimit, "smtp:pause")
    if pause is not None and pause.window_start > now:
        return None
    minute_count = db.get(LoginLimit, "smtp:minute")
    if (
        minute_count is not None
        and minute_count.window_start >= minute
        and minute_count.attempts >= adapter.per_minute
    ):
        return None
    # Keep the whole oldest hour, so no rolling 24-hour period can exceed the cap.
    buckets = LoginLimit.client.startswith("smtp:hour:")
    cutoff = hour - timedelta(hours=24)
    db.execute(delete(LoginLimit).where(buckets, LoginLimit.window_start < cutoff))
    attempts, oldest = db.execute(
        select(
            func.coalesce(func.sum(LoginLimit.attempts), 0),
            func.min(LoginLimit.window_start),
        ).where(buckets)
    ).one()
    if attempts >= adapter.per_day:
        pause_smtp(db, oldest + timedelta(hours=25))
        logger.warning("SMTP daily limit reached; queued mail will wait for capacity")
        return None
    return (("smtp:minute", minute), (f"smtp:hour:{hour.isoformat()}", hour))


def deliver_mail(engine: Engine, adapter: MailAdapter) -> bool:
    booking_id: UUID | None = None
    with Session(engine) as db, db.begin():
        if isinstance(adapter, SmtpSender):
            # Serialize priority selection and quota reservations across workers.
            db.execute(select(func.pg_advisory_xact_lock(15052, 0)))
        now = func.clock_timestamp()
        priority = or_(
            OutboxJob.kind.in_(("confirm_order", *order_mail_kinds)),
            exists().where(
                OutboxJob.kind == mail_kind,
                MailProof.id == cast(OutboxJob.payload["proof_id"].astext, Uuid),
                MailProof.purpose.in_(
                    (
                        "verify",
                        "reset",
                        "access",
                        "claim",
                        "social_signup",
                        "social_existing",
                        "password_changed",
                        "deletion_requested",
                        "staff_invite",
                    )
                ),
            ),
        )
        job = db.scalar(
            select(OutboxJob)
            .where(
                OutboxJob.kind.in_(mail_job_kinds),
                OutboxJob.next_run_at <= now,
                or_(
                    OutboxJob.status == "pending",
                    (OutboxJob.status == "leased") & (OutboxJob.lease_until <= now),
                ),
            )
            .order_by(
                ~priority,
                # Many can wait for one product: other mail never stands behind them.
                OutboxJob.kind == stock_mail_kind,
                OutboxJob.next_run_at,
                OutboxJob.operation_key,
            )
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if job is None:
            return False
        # A worker that died while submitting: the server may have the message.
        if job.status == "leased" and job.payload.get("smtp_attempt"):
            mark_unknown(db, job)
            return True
        if job.kind in reminder_mail_kinds:
            booking_id = UUID(job.payload["booking_id"])
            # Booking changes lock the booking before the outbox. Skip contention
            # here so a change can finish before the worker reads or sends its mail.
            booking = db.get(Booking, booking_id, with_for_update={"skip_locked": True})
            if booking is None and db.get(Booking, booking_id) is not None:
                # Step aside, so that one locked visit does not stop all other mail.
                job.next_run_at = database_time(db) + first_backoff
                return True
        if counted_sends(job) >= max_mail_attempts:
            job.status = "failed"
            job.next_run_at = database_time(db)
            job.lease_until = None
            close_stock_alert(db, job)
            return True
        if job.kind == mail_kind:
            proof = db.get(MailProof, UUID(job.payload["proof_id"]))
            if proof is not None and proof.purpose == "reset" and proof.user_id is None:
                db.delete(proof)
                job.status = "skipped"
                job.lease_until = None
                return True
            if isinstance(adapter, SmtpSender) and (
                proof is None
                or proof.used_at is not None
                or proof.expires_at <= db.scalars(select(now)).one()
            ):
                job.status = "skipped"
                job.lease_until = None
                return True
        windows: tuple[tuple[str, datetime], ...] = ()
        if isinstance(adapter, SmtpSender):
            available = smtp_quota(db, adapter)
            if available is None:
                return False
            windows = available
        try:
            message = prepare_message(db, job, adapter)
            if message is not None:
                check_recipient(message.recipient, message.purpose, adapter)
        except MailSkipped:
            job.status = "skipped"
            job.lease_until = None
            close_stock_alert(db, job)
            return True
        if message is None:
            job.status = "done"
            job.lease_until = None
            return True
        for quota_key, start in windows:
            count_attempt(db, quota_key, start)
        if "smtp_attempt" in job.payload:
            job.payload = {**job.payload, "smtp_attempt": False}
        job.status = "leased"
        job.lease_until = now + timedelta(minutes=1)
        job.lease_generation += 1
        key, generation = job.operation_key, job.lease_generation

    def mark_submitting() -> None:
        with Session(engine) as db, db.begin():
            leased = db.scalar(
                select(OutboxJob)
                .where(
                    OutboxJob.operation_key == key,
                    OutboxJob.lease_generation == generation,
                    OutboxJob.status == "leased",
                    OutboxJob.lease_until > func.clock_timestamp(),
                )
                .with_for_update()
            )
            if leased is None:
                raise MailUnavailable("SMTP lease ended before submission")
            leased.payload = {**leased.payload, "smtp_attempt": True}

    def submit(db: Session, message: MailMessage) -> Exception | None:
        error: Exception | None = None
        try:
            if isinstance(adapter, SmtpSender):
                adapter.send(message, mark_submitting=mark_submitting)
            else:
                adapter.send(message)
        except (
            MailRejected,
            MailSkipped,
            MailAccessDenied,
            MailThrottled,
            OSError,
        ) as failure:
            error = failure
        if isinstance(adapter, SmtpSender) and isinstance(error, MailThrottled):
            now = db.scalars(select(func.clock_timestamp())).one()
            pause_smtp(db, now + (error.retry_after or first_backoff))
            logger.warning("SMTP provider throttled delivery; queued mail will wait")
        record_send(db, key, generation, error)
        return error

    error: Exception | None = None
    if booking_id is None:
        # No transaction stays open while the provider answers.
        with Session(engine) as db:
            error = submit(db, message)
            db.commit()
    else:
        # The booking stays locked until the result is recorded, so no cancellation
        # or rescheduling can cross the send. The job row stays free for
        # mark_submitting, which has to commit before the message leaves.
        with Session(engine) as db, db.begin():
            db.get(Booking, booking_id, with_for_update=True)
            leased = db.scalar(
                select(OutboxJob).where(
                    OutboxJob.operation_key == key,
                    OutboxJob.lease_generation == generation,
                    OutboxJob.status == "leased",
                    OutboxJob.lease_until > func.clock_timestamp(),
                )
            )
            if leased is None:
                return True
            # The booking may have changed before this lock: write the mail again.
            try:
                fresh = prepare_message(db, leased, adapter)
                if fresh is not None:
                    check_recipient(fresh.recipient, fresh.purpose, adapter)
            except MailSkipped:
                record_send(db, key, generation, MailSkipped())
                return True
            if fresh is None:
                leased.status = "done"
                leased.lease_until = None
                return True
            error = submit(db, fresh)
    if isinstance(error, MailAccessDenied):
        raise error
    return True


def uncounted_sends(job: OutboxJob) -> int:
    """Leases that ended in a refusal of the account, not of this mail."""
    return int(job.payload.get("uncounted_sends", 0))


def counted_sends(job: OutboxJob) -> int:
    return (
        job.lease_generation
        - uncounted_sends(job)
        - int(job.payload.get("retry_offset", 0))
    )


def mark_unknown(db: Session, job: OutboxJob) -> None:
    """The server may have the message, so only an administrator sends it again."""
    job.status = "unknown"
    job.lease_until = None
    job.next_run_at = database_time(db)
    logger.warning("Mail may or may not have been sent: %s", job.operation_key)
    close_stock_alert(db, job)


def record_send(
    db: Session, key: str, generation: int, error: Exception | None
) -> None:
    job = db.scalar(
        select(OutboxJob)
        .where(
            OutboxJob.operation_key == key,
            OutboxJob.lease_generation == generation,
            OutboxJob.status == "leased",
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if job is None:
        return
    job.lease_until = None
    if isinstance(error, (MailSkipped, MailOutcomeUnknown)):
        if isinstance(error, MailOutcomeUnknown):
            mark_unknown(db, job)
            return
        job.status = "skipped"
        close_stock_alert(db, job)
        return
    # A timeout or a missing lease acknowledgement leaves a gap forever.
    if (
        isinstance(
            error, (MailRejected, MailUnavailable, MailThrottled, MailAccessDenied)
        )
        and job.payload.get("unsent_through", 0) == generation - 1
    ):
        job.payload = {**job.payload, "unsent_through": generation}
    if error is None or isinstance(error, MailRejected):
        job.status = "done" if error is None else "failed"
        if error is not None:
            job.next_run_at = database_time(db)
        close_stock_alert(db, job)
        return
    now = db.scalars(select(func.clock_timestamp())).one()
    uncounted = uncounted_sends(job)
    if isinstance(error, MailAccessDenied):
        job.payload = {**job.payload, "uncounted_sends": uncounted + 1}
        job.status = "pending"
    elif isinstance(error, MailThrottled) or (
        # An outage does not end a request; order mail keeps to its few attempts.
        job.kind == stock_mail_kind and isinstance(error, MailUnavailable)
    ):
        job.next_run_at = now + (error.retry_after or backoff(uncounted))
        payload = {**job.payload, "uncounted_sends": uncounted + 1}
        if job.kind == mail_kind:
            proof = db.get(MailProof, UUID(payload["proof_id"]))
            give_up_at = proof.expires_at if proof is not None else now
        elif job.kind in reminder_mail_kinds:
            booking = db.get(Booking, UUID(payload["booking_id"]))
            give_up_at = booking.starts_at if booking is not None else now
        else:
            since = payload.setdefault("throttled_since", now.isoformat())
            give_up_at = datetime.fromisoformat(since) + throttled_mail_lifetime
        job.payload = payload
        job.status = "pending" if job.next_run_at < give_up_at else "failed"
    else:
        attempts = counted_sends(job)
        if job.kind == stock_mail_kind:
            # Each of these may have arrived, so few of them, but over two hours.
            job.next_run_at = now + first_backoff * 8 ** (attempts - 1)
        else:
            job.next_run_at = now + backoff(attempts - 1)
        job.status = "pending" if attempts < max_mail_attempts else "failed"
    if job.status == "failed":
        job.next_run_at = now
    close_stock_alert(db, job)


push_job_kinds = tuple(f"push_{k}" for k in push_kinds)


def deliver_push(engine: Engine) -> bool:
    from tori.push import push_order, send_push, vapid_public_key

    if not vapid_public_key():
        # Jobs are queued only with a key set: they wait until that key is usable.
        return False
    with Session(engine) as db, db.begin():
        now = func.clock_timestamp()
        job = db.scalar(
            select(OutboxJob)
            .where(
                OutboxJob.kind.in_(push_job_kinds),
                OutboxJob.next_run_at <= now,
                or_(
                    OutboxJob.status == "pending",
                    (OutboxJob.status == "leased") & (OutboxJob.lease_until <= now),
                ),
            )
            .order_by(OutboxJob.next_run_at, OutboxJob.operation_key)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if job is None:
            return False
        if job.lease_generation >= max_mail_attempts:
            job.status = "failed"
            job.lease_until = None
            return True
        user_id = UUID(job.payload["user_id"])
        notice_id = str(job.payload.get("notice_id") or "")
        # Older jobs without a recipient snapshot cannot be sent to current devices.
        ids = job.payload.get("pending_subscriptions", [])
        rejected = bool(job.payload.get("rejected"))
        if not ids or not notice_id or push_order(db, job.order_id, user_id) is None:
            job.status = "failed" if rejected else "done"
            job.lease_until = None
            return True
        job.status = "leased"
        job.lease_until = database_time(db) + timedelta(minutes=2)
        job.lease_generation += 1
        key, generation = job.operation_key, job.lease_generation

    retry = []
    gone = []
    for identifier in ids:
        with Session(engine) as db:
            sub = db.execute(
                select(
                    PushSubscription.endpoint,
                    PushSubscription.p256dh,
                    PushSubscription.auth,
                )
                .join(LoginSession, LoginSession.id == PushSubscription.session_id)
                .join(User, User.id == LoginSession.user_id)
                .where(
                    PushSubscription.id == UUID(identifier),
                    PushSubscription.user_id == user_id,
                    User.id == user_id,
                    User.active,
                    User.role == "customer",
                    LoginSession.role == User.role,
                    LoginSession.expires_at > now,
                )
            ).one_or_none()
        if sub is None:
            continue
        result = send_push(
            *sub, {"subscription_id": identifier, "notice_id": notice_id}
        )
        if result == "retry":
            retry.append(identifier)
        elif result == "gone":
            gone.append(UUID(identifier))
        elif result == "rejected":
            rejected = True

    with Session(engine) as db, db.begin():
        job = db.scalar(
            select(OutboxJob)
            .where(
                OutboxJob.operation_key == key,
                OutboxJob.lease_generation == generation,
                OutboxJob.status == "leased",
            )
            .with_for_update()
        )
        if job is not None:
            if gone:
                db.execute(
                    delete(PushSubscription).where(PushSubscription.id.in_(gone))
                )
            job.payload = {
                **job.payload,
                "pending_subscriptions": retry,
                "rejected": rejected,
            }
            job.lease_until = None
            if retry:
                job.status = "pending" if generation < max_mail_attempts else "failed"
                job.next_run_at = database_time(db) + backoff(generation - 1)
            else:
                job.status = "failed" if rejected else "done"
    return True


def run_mail_worker(engine: Engine, adapter: MailAdapter | None, stop: Event) -> None:
    while not stop.is_set():
        try:
            delivered = (
                (adapter is not None and deliver_mail(engine, adapter))
                or deliver_push(engine)
                or (adapter is not None and queue_stock_mail(engine))
            )
        except SQLAlchemyError as error:
            # The error text can hold mail addresses, so log only its type.
            logger.warning("Mail worker database error: %s", type(error).__name__)
            stop.wait(5)
            continue
        if not delivered:
            stop.wait(1)


def main() -> None:
    from tori.db import database_engine
    from tori.push import vapid_public_key

    adapter: MailAdapter | None = None
    push_key = vapid_public_key()
    # Untrimmed like in compose.prod.yaml, which lets the API queue alerts for any value.
    bad_push_key = not push_key and os.environ.get("VAPID_PRIVATE_KEY")
    if bad_push_key:
        logger.warning("VAPID_PRIVATE_KEY is unusable; queued push alerts will wait")
    try:
        smtp = SmtpSender.from_env()
        if smtp is not None or os.environ.get("MAILTRAP_API_TOKEN", "").strip():
            adapter = smtp or MailtrapSandbox.from_env()
        elif bad_push_key:
            raise ValueError("Mail is off and VAPID_PRIVATE_KEY is blank or malformed")
        elif not push_key:
            adapter = MailtrapSandbox.from_env()
    except ValueError as error:
        raise SystemExit(str(error)) from None
    stop = Event()

    def request_stop(_signal: int, _frame: object) -> None:
        stop.set()

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    engine = database_engine()
    try:
        run_mail_worker(engine, adapter, stop)
    except MailAccessDenied as error:
        raise SystemExit(str(error)) from None
    finally:
        engine.dispose()


def is_demo_activity(email: str) -> bool:
    return email.lower().endswith("@" + demo_activity_domain)


def by_demo_customer() -> ColumnElement[bool]:
    """Holds for an order that a customer of `python -m tori.demo --activity` placed."""
    return Order.principal.in_(
        select(User.id).where(
            func.lower(User.email).endswith("@" + demo_activity_domain)
        )
    )


def provider_skips(email: str, purpose: str, *, smtp: bool) -> bool:
    return suppressed_recipient(email) if smtp else purpose == "staff_invite"


def check_recipient(email: str, purpose: str, adapter: MailAdapter | None) -> None:
    if is_demo_activity(email) or (
        isinstance(adapter, (SmtpSender, MailtrapSandbox))
        and provider_skips(email, purpose, smtp=isinstance(adapter, SmtpSender))
    ):
        raise MailSkipped


def prepare_message(
    db: Session, job: OutboxJob, adapter: MailAdapter | None = None
) -> MailMessage | None:
    origin = os.environ.get("APP_ORIGIN", "http://localhost:5173").rstrip("/")
    if job.kind == "confirm_order" or job.kind in order_mail_kinds:
        assert job.order_id is not None
        order = db.get(Order, job.order_id)
        assert order is not None
        contact = order.snapshot.get("contact")
        email = contact.get("email") if isinstance(contact, dict) else None
        if not isinstance(email, str) or not email:
            return None
        check_recipient(email, job.kind, adapter)
        link = f"{origin}/orders/{order.id}"
        if job.kind == "confirm_order":
            # Imported late: fulfilment reaches this module through order_access.
            from tori.fulfilment import cancelled_orders

            if order.state != "kept" or cancelled_orders(db, [order.id]):
                return None
            payment = db.get(Payment, order.id)
            if payment is not None and payment.state == "deposit_paid":
                if (
                    order.deadline is None
                    or order.currency != "VND"
                    or payment.currency != order.currency
                    or not 0 < payment.expected_minor < order.total_minor
                ):
                    return None
                deposit_locale = order_mail_locale(order)
                body = deposit_text(order, payment, deposit_locale, database_time(db))
                return MailMessage(
                    email,
                    job.kind,
                    link,
                    mail_label(
                        ("Đã nhận tiền cọc", "Deposit received"), deposit_locale
                    ),
                    body,
                    deposit_locale,
                    ("Xem đơn hàng", "View order"),
                    emphasis_row=1,
                )
            elif (
                payment is not None
                and payment.method == "cash_delivery"
                and payment.state == "cash_due"
            ):
                if (
                    payment.currency != "VND"
                    or order.currency != payment.currency
                    or payment.expected_minor <= 0
                    or payment.expected_minor != order.total_minor
                ):
                    return None
                cash_locale = order_mail_locale(order)
                return MailMessage(
                    email,
                    job.kind,
                    link,
                    mail_label(
                        ("Trả tiền mặt khi nhận hàng", "Pay cash on delivery"),
                        cash_locale,
                    ),
                    cash_door_text(db, order, payment, cash_locale),
                    cash_locale,
                    ("Xem đơn hàng", "View order"),
                    emphasis_row=0,
                )
            confirmation_locale = order_mail_locale(order)
            rows = confirmation_rows(db, order, confirmation_locale)
            return MailMessage(
                email,
                job.kind,
                link,
                mail_label(
                    ("Đơn hàng đã được xác nhận", "Order confirmed"),
                    confirmation_locale,
                ),
                "\n".join(rows),
                confirmation_locale,
                ("Xem và theo dõi đơn hàng", "View and track order"),
                emphasis_row=len(rows) - 1,
            )
        return order_mail(db, job, order, email, link)
    if job.kind in reminder_mail_kinds:
        return visit_reminder_message(db, job, origin)
    if job.kind == stock_mail_kind:
        return stock_message(db, job, origin)
    if job.kind == ride_mail_kind:
        return ride_message(db, job, origin)
    proof = db.scalar(
        select(MailProof).where(
            MailProof.id == UUID(job.payload["proof_id"]),
            MailProof.used_at.is_(None),
            MailProof.expires_at > func.clock_timestamp(),
        )
    )
    if proof is None:
        return None
    purpose = proof.purpose
    check_recipient(proof.email, purpose, adapter)
    if (
        purpose == "social_signup"
        and db.scalar(
            select(User.id).where(
                func.lower(User.email) == normalize_email(proof.email)
            )
        )
        is not None
    ):
        purpose = "social_existing"
    requested_locale = job.payload.get("locale")
    locale: Locale | None = (
        requested_locale if requested_locale in ("vi", "en") else None
    )
    path = job.payload.get("path") or notices.get(purpose)
    action = account_mail_actions[purpose]
    if purpose in event_mail_text:
        vi, en = (event_mail_text[purpose][language] for language in ("vi", "en"))
        subject = mail_label((vi[0], en[0]), locale)
        bodies = (vi[1], en[1])
        if purpose == "trade_in_answer" and (
            trade_in := job.payload.get("trade_in_id")
        ):
            asked = db.execute(
                select(TradeIn.requested_at, Store.name_vi, Store.name_en)
                .join(Store, Store.id == TradeIn.store_id)
                .where(TradeIn.id == UUID(trade_in))
            ).one_or_none()
            if asked is not None:
                # The start of its id; the trade-in page shows the same.
                number = trade_in[:8].upper()
                day = f"{asked.requested_at.astimezone(local_time):%d/%m/%Y}"
                bodies = (
                    f"Yêu cầu {number} · {day} · {asked.name_vi}",
                    f"Request {number} · {day} · {asked.name_en}",
                )
        if purpose == "support_reply" and path and path.startswith("/orders/"):
            action = view_order
            bodies = (
                "Xem tin nhắn trong đơn hàng.",
                "Read the message in your order.",
            )
    else:
        bilingual_subject, bilingual_body = account_mail_text[purpose]
        subject = (
            bilingual_subject
            if locale is None
            else bilingual_subject.split(" / ", 1)[locale == "en"]
        )
        vi_body, en_body = bilingual_body.split("\n\n", 1)
        bodies = (vi_body, en_body)
    body = mail_languages(bodies, locale)
    after_action = mail_languages(account_mail_footer.get(purpose, ("", "")), locale)
    if purpose in notices:
        return MailMessage(
            proof.email,
            purpose,
            f"{origin}{path}",
            subject,
            body,
            locale,
            action,
            after_action=after_action,
        )
    token = secrets.token_urlsafe(32)
    db.add(MailProofToken(token_hash=token_hash(token), proof_id=proof.id))
    query = (
        "?next=checkout"
        if purpose == "social_signup" and job.payload.get("path") == "/checkout"
        else ""
    )
    return MailMessage(
        proof.email,
        proof.purpose,
        f"{origin}{paths[proof.purpose]}{query}#token={token}",
        subject,
        body,
        locale,
        action,
        after_action=after_action,
    )


def refund_way(text: str, payment: Payment | None) -> str:
    """The texts name the card; money that came by bank transfer goes back that way."""
    if payment is None or payment.method != "bank_transfer":
        return text
    return text.replace("vào thẻ", "vào tài khoản ngân hàng").replace(
        "your card", "your bank account"
    )


def not_accepted_mail(
    db: Session,
    job: OutboxJob,
    order: Order,
    locale: Locale | None,
    email: str,
    link: str,
) -> MailMessage | None:
    """The mail about a parcel nobody took, or None once it is no longer true."""
    shipment = db.get(Shipment, UUID(job.payload["shipment_id"]))
    payment = db.get(Payment, order.id)
    if shipment is None or shipment.order_id != order.id or payment is None:
        return None
    cash = payment.method == "cash_delivery"
    # A cash order has no later mail of the parcel being back, so this one stays true.
    ended = ("returning", "returned") if cash else ("returning",)
    paid = db.scalar(
        select(func.sum(OrderUnit.net_minor)).where(
            OrderUnit.shipment_id == shipment.id
        )
    )
    pays = "cash" if cash else "card" if paid else "free"
    ride = db.scalar(select(exists().where(DeliveryTrip.shipment_id == shipment.id)))
    contact = None
    after_action = ""
    if job.kind == "notify_missed":
        if shipment.status != "shipped":
            return None
        subject = mail_label(
            (missed_mail_text["vi"][0], missed_mail_text["en"][0]), locale
        )
        body = mail_label(
            (missed_mail_text["vi"][1], missed_mail_text["en"][1]), locale
        )
        after_action = mail_label(
            (missed_again["vi", pays], missed_again["en", pays]), locale
        )
        contact = (
            mail_label(
                (
                    "Cần sửa thông tin giao hàng?",
                    "Need to correct your delivery details?",
                ),
                locale,
            ),
            mail_label(("Liên hệ cửa hàng", "Contact the shop"), locale),
        )
    else:
        if shipment.status not in ended:
            return None
        action = job.payload.get("action")
        if action not in ("refuse", "absent"):
            return None
        subject = mail_label(
            (not_delivered_subject["vi"], not_delivered_subject["en"]), locale
        )
        why = mail_label(
            (not_delivered_why["vi", action], not_delivered_why["en", action]), locale
        )
        money = mail_label(
            (not_delivered_money["vi", pays], not_delivered_money["en", pays]), locale
        )
        body = f"{why}\n{refund_way(money, payment)}"
    return MailMessage(
        email,
        job.kind,
        link,
        simulation_subject(subject, locale) if ride else subject,
        f"{order_reference(order, locale)}\n{body}",
        locale,
        order_mail_actions[job.kind],
        support_note=contact,
        after_action=after_action,
    )


def order_mail(
    db: Session, job: OutboxJob, order: Order, email: str, link: str
) -> MailMessage | None:
    """Render the current event in the order's language."""
    # Imported late: fulfilment reaches this module through order_access.
    from tori.fulfilment import pickup_open, pickup_units_active

    # A job that was never retried still carries the time it was queued.
    now = db.scalars(select(func.clock_timestamp())).one()
    # A safety warning is better late than never; the checks below drop a settled one.
    if (
        job.kind != "notify_fit_withdrawal"
        and job.next_run_at < now - order_mail_lifetime
    ):
        return None
    text = job.kind
    locale = order_mail_locale(order)
    if job.kind in ("notify_missed", "notify_not_delivered"):
        return not_accepted_mail(db, job, order, locale, email, link)
    simulated = False
    rows = [order_reference(order, locale)]
    names: list[str] = []
    if job.kind == "notify_fit_withdrawal":
        evidence_id = int(job.payload["evidence_id"])
        notices = db.execute(
            select(Booking.name, FitNotice.resolution)
            .join(FitNotice, FitNotice.booking_id == Booking.id)
            .where(Booking.order_id == order.id, FitNotice.evidence_id == evidence_id)
            .order_by(Booking.name)
        ).all()
        if notices:
            units = set(
                db.scalars(
                    select(OrderUnit.disposition)
                    .join(OrderLine)
                    .where(OrderLine.order_id == order.id)
                )
            )
            names = [name for name, resolution in notices if resolution is None]
            cancelled = bool(units) and "active" not in units
            if order.state != "kept" or cancelled or not names:
                return None
        elif order.abandoned:
            text = "fit_not_accepted"
            names = list(
                db.scalars(
                    select(Booking.name)
                    .where(
                        Booking.order_id == order.id,
                        Booking.fit_pin == str(evidence_id),
                    )
                    .order_by(Booking.name)
                )
            )
        else:
            return None
    elif order.state != "kept":
        return None
    elif job.kind == "invite_pickup":
        appointment = db.get(Appointment, order.id)
        if (
            not pickup_units_active(db, order)
            or (appointment is not None and appointment.state == "collected")
            # Without an appointment the mail asks to choose a time, which stays true.
            or (appointment is not None and not pickup_open(db, order, now))
        ):
            return None
    elif job.kind != "notify_warranty":
        shipment = db.get(Shipment, UUID(job.payload["shipment_id"]))
        if (
            shipment is None
            or shipment.order_id != order.id
            or shipment.status != shipment_mail_status[job.kind]
        ):
            return None
        simulated = (
            db.scalar(select(exists().where(DeliveryTrip.shipment_id == shipment.id)))
            is True
        )
        if shipment.status == "shipped":
            # Dispatch without tracking is the application's simulation path.
            simulated = simulated or (
                job.kind == "notify_shipped_simulated" and not shipment.tracking
            )
            text = "notify_shipped_simulated" if simulated else "notify_shipped"
            if not simulated:
                if shipment.tracking:
                    tracking = mail_label(("Mã vận đơn", "Tracking number"), locale)
                    rows.append(f"{tracking}\t{shipment.tracking}")
                promised = mail_label(
                    ("Ngày giao dự kiến", "Estimated delivery"), locale
                )
                rows.append(f"{promised}\t{shipment.promised_on:%d/%m/%Y}")
        elif job.kind == "notify_delivered":
            if simulated:
                text = "notify_delivered_simulated"
            elif shipment.delivered_at is not None:
                delivered = mail_label(
                    ("Giờ giao (giờ Việt Nam)", "Delivered (Vietnam time)"), locale
                )
                rows.append(
                    f"{delivered}\t{shipment.delivered_at.astimezone(local_time):%H:%M %d/%m/%Y}"
                )
        elif job.kind == "notify_returned" and db.scalar(
            select(
                exists().where(
                    RefundUnit.unit_id == OrderUnit.id,
                    OrderUnit.shipment_id == shipment.id,
                )
            )
        ):
            money = mail_label(
                (goods_refund["vi"].strip(), goods_refund["en"].strip()), locale
            )
            rows.append(refund_way(money, db.get(Payment, order.id)))
    vi, en = (order_mail_text[text][language] for language in ("vi", "en"))
    subject = mail_label((vi[0], en[0]), locale)
    body = mail_label((vi[1], en[1]), locale) if vi[1] else ""
    contact = None
    if text in ("notify_fit_withdrawal", "notify_shipped_simulated"):
        rows.insert(0, body)
    elif body:
        rows.insert(1, body)
    if text in ("notify_fit_withdrawal", "fit_not_accepted"):
        if names:
            affected = mail_label(("Lịch hẹn liên quan", "Affected bookings"), locale)
            rows.append(f"{affected}\t{', '.join(dict.fromkeys(names))}")
        if reason := job.payload.get("reason"):
            reason_label = mail_label(("Lý do", "Reason"), locale)
            rows.append(f"{reason_label}\t{reason}")
        contact = (
            mail_label(
                ("Nhắn cửa hàng để được hỗ trợ.", "Message the shop for help."), locale
            ),
            mail_label(("Mở Hỗ trợ", "Open support"), locale),
        )
    return MailMessage(
        email,
        job.kind,
        link,
        simulation_subject(subject, locale) if simulated else subject,
        "\n".join(rows),
        locale,
        order_mail_actions[text],
        support_note=contact,
    )


def simulation_subject(subject: str, locale: Locale | None) -> str:
    if locale is not None:
        return simulated_ride[locale] + subject
    vi, en = subject.split(" / ", 1)
    return f"{simulated_ride['vi']}{vi} / {simulated_ride['en']}{en}"


if __name__ == "__main__":
    main()
