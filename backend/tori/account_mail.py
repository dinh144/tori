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
from urllib.parse import quote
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
confirm_order_text: dict[Locale, tuple[str, str]] = {
    "vi": (
        "Xác nhận đơn hàng Tori của bạn",
        (
            "Cảm ơn bạn đã đặt hàng tại Tori. Đơn hàng của bạn đã được xác nhận. "
            "Mở liên kết bên dưới để xem chi tiết và theo dõi trạng thái đơn hàng."
        ),
    ),
    "en": (
        "Your Tori order is confirmed",
        (
            "Thank you for ordering from Tori. Your order has been confirmed. "
            "Open the link below to view your order details and track its status."
        ),
    ),
}
account_mail_text: dict[str, tuple[str, str]] = {
    "verify": (
        "Xác nhận tài khoản Tori / Verify your Tori account",
        (
            "Bạn đã yêu cầu tạo tài khoản tại Tori. Mở liên kết bên dưới để xác nhận "
            "email và đặt mật khẩu (liên kết có hiệu lực trong 30 phút). Nếu bạn "
            "không thực hiện yêu cầu này, hãy bỏ qua email này.\n\n"
            "You requested to create a Tori account. Open the link below to verify "
            "your email and set your password (the link expires in 30 minutes). If "
            "you did not request this, you can safely ignore this email."
        ),
    ),
    "reset": (
        "Đặt lại mật khẩu Tori / Reset your Tori password",
        (
            "Bạn đã yêu cầu đặt lại mật khẩu tài khoản Tori. Mở liên kết bên dưới để "
            "đặt mật khẩu mới (liên kết có hiệu lực trong 30 phút). Nếu bạn không "
            "thực hiện yêu cầu này, hãy bỏ qua email này.\n\n"
            "You requested to reset your Tori account password. Open the link below "
            "to set a new password (the link expires in 30 minutes). If you did not "
            "request this, you can safely ignore this email."
        ),
    ),
    "access": (
        "Mở đơn hàng Tori của bạn / Open your Tori order",
        (
            "Bạn đã yêu cầu xem một đơn hàng đặt không cần tài khoản. Mở liên kết bên "
            "dưới để xem đơn hàng (liên kết có hiệu lực trong 30 phút). Nếu bạn không "
            "thực hiện yêu cầu này, hãy bỏ qua email này và đừng chuyển tiếp nó.\n\n"
            "You asked to see an order that was placed without an account. Open the "
            "link below to see it (the link expires in 30 minutes). If you did not "
            "request this, ignore this email and do not forward it."
        ),
    ),
    "claim": (
        "Thêm đơn hàng vào tài khoản Tori / Add an order to your Tori account",
        (
            "Có yêu cầu thêm đơn hàng đặt bằng email này vào một tài khoản Tori. Hãy "
            "đăng nhập vào tài khoản đã gửi yêu cầu, rồi mở liên kết bên dưới (liên kết "
            "có hiệu lực trong 30 phút). Nếu bạn không thực hiện yêu cầu này, hãy bỏ "
            "qua email này và đừng chuyển tiếp nó.\n\n"
            "Someone asked to add an order placed with this email address to a Tori "
            "account. Sign in to the account that asked, then open the link below (the "
            "link expires in 30 minutes). If you did not request this, ignore this "
            "email and do not forward it."
        ),
    ),
    "social_signup": (
        "Xác nhận email để tạo tài khoản Tori / Confirm your email for Tori",
        (
            "Bạn đã bắt đầu tạo tài khoản Tori bằng Google hoặc Facebook. Mở liên kết "
            "bên dưới trong chính trình duyệt đó để hoàn tất (liên kết có hiệu lực "
            "trong 30 phút). Nếu bạn không thực hiện yêu cầu này, hãy bỏ qua email "
            "này.\n\n"
            "You started to create a Tori account with Google or Facebook. Open the "
            "link below in the same browser to finish (the link expires in 30 "
            "minutes). If you did not request this, you can safely ignore this email."
        ),
    ),
    "stock_alert": (
        "Xác nhận nhận tin có hàng lại / Confirm your back-in-stock email",
        (
            "Bạn đã nhờ Tori báo khi một sản phẩm có hàng lại. Mở liên kết bên dưới để "
            "xác nhận email trong vòng 30 phút. Sau khi xác nhận, hãy giữ email này: "
            "chính liên kết đó dùng để hủy, không cần tài khoản. Nếu bạn không thực "
            "hiện yêu cầu này, hãy bỏ qua email này và bạn sẽ không nhận tin có hàng.\n\n"
            "You asked Tori to tell you when a product is back in stock. Open the link "
            "below to confirm your email within 30 minutes. Once confirmed, keep this "
            "email: the same link cancels the request, without an account. If you did "
            "not request this, ignore this email and no stock email will be sent."
        ),
    ),
    "staff_invite": (
        "Lời mời làm nhân viên Tori / Invitation to the Tori staff",
        (
            "Quản trị viên của Tori mời bạn làm nhân viên. Mở liên kết bên dưới để "
            "nhận lời (liên kết dùng một lần và có hiệu lực trong 72 giờ). Nếu bạn đã "
            "có tài khoản Tori với email này, hãy đăng nhập trước. Nếu bạn không chờ "
            "lời mời này, hãy bỏ qua email này và đừng chuyển tiếp nó.\n\n"
            "An administrator of Tori invites you to join the staff. Open the link "
            "below to accept (it works once and expires in 72 hours). If you already "
            "have a Tori account with this email address, sign in first. If you did "
            "not expect this, ignore this email and do not forward it."
        ),
    ),
    "social_existing": (
        "Bạn đã có tài khoản Tori / You already have a Tori account",
        (
            "Có người vừa dùng Google hoặc Facebook để đăng ký Tori bằng email này, "
            "nhưng email này đã có tài khoản. Hãy đăng nhập theo cách bạn vẫn dùng. "
            "Nếu không phải bạn, hãy bỏ qua email này.\n\n"
            "Someone just used Google or Facebook to sign up at Tori with this email "
            "address, but it already has an account. Sign in the way you usually do. "
            "If this was not you, you can safely ignore this email."
        ),
    ),
    "password_changed": (
        "Mật khẩu Tori của bạn đã được đổi / Your Tori password was changed",
        (
            "Mật khẩu tài khoản Tori của bạn vừa được đổi và các thiết bị khác đã bị "
            "đăng xuất. Nếu không phải bạn đổi, hãy mở liên kết bên dưới để đặt lại "
            "mật khẩu ngay.\n\n"
            "The password of your Tori account was changed and other devices were "
            "signed out. If this was not you, open the link below to set a new "
            "password right away."
        ),
    ),
    "deletion_requested": (
        "Yêu cầu xóa tài khoản Tori / Request to delete your Tori account",
        (
            "Chúng tôi đã nhận được yêu cầu xóa tài khoản Tori của bạn. Tài khoản vẫn "
            "còn cho đến khi cửa hàng xác nhận. Nếu không phải bạn yêu cầu, hãy mở "
            "liên kết bên dưới để rút yêu cầu và đổi mật khẩu.\n\n"
            "We received a request to delete your Tori account. The account stays "
            "until the shop confirms it. If this was not you, open the link below to "
            "withdraw the request and change your password."
        ),
    ),
}
stock_mail_text: dict[Locale, tuple[str, str]] = {
    "vi": (
        "Đã có hàng lại: {name}",
        (
            "{version} đã có hàng lại tại Tori. Bạn đã nhờ chúng tôi báo tin này, và đây "
            "là email duy nhất cho lần đăng ký đó. Cửa hàng không giữ hàng cho bạn, nên "
            "sản phẩm có thể hết trước khi bạn đặt. Mở liên kết bên dưới để xem."
        ),
    ),
    "en": (
        "Back in stock: {name}",
        (
            "{version} is back in stock at Tori. You asked us to tell you, and this is "
            "the only email for that request. It is not reserved for you and may sell "
            "out before you order. Open the link below to see it."
        ),
    ),
}
# The store answered an account. Only that: its words can be private or withdrawn later.
# A trade-in answer also names the request by its number, day and store, never by typed
# text.
event_mail_text: dict[str, dict[Locale, tuple[str, str]]] = {
    "trade_in_answer": {
        "vi": (
            "Cửa hàng đã trả lời yêu cầu thu cũ đổi mới của bạn",
            (
                "Cửa hàng đã trả lời yêu cầu thu cũ đổi mới của bạn. "
                "Mở liên kết bên dưới để xem câu trả lời."
            ),
        ),
        "en": (
            "The store answered your trade-in request",
            (
                "The store answered your trade-in request. "
                "Open the link below to read the answer."
            ),
        ),
    },
    "repair_quote": {
        "vi": (
            "Bạn có báo giá sửa chữa từ Tori",
            (
                "Xưởng đã gửi báo giá sửa chữa cho lịch hẹn của bạn. "
                "Mở liên kết bên dưới để xem báo giá."
            ),
        ),
        "en": (
            "You have a repair quote from Tori",
            (
                "The workshop sent a repair quote for your visit. "
                "Open the link below to read it."
            ),
        ),
    },
    "support_reply": {
        "vi": (
            "Cửa hàng đã trả lời tin nhắn của bạn",
            (
                "Nhân viên cửa hàng đã trả lời bạn. "
                "Mở liên kết bên dưới rồi xem ở trang Hỗ trợ."
            ),
        ),
        "en": (
            "The store replied to your message",
            (
                "Our staff replied to you. "
                "Open the link below and read it on the Support page."
            ),
        ),
    },
}
order_mail_text = {
    "notify_warranty": {
        "vi": (
            "Cửa hàng đã trả lời yêu cầu bảo hành của bạn",
            (
                "Cửa hàng đã trả lời yêu cầu bảo hành trong đơn hàng của bạn. "
                "Mở đơn hàng để xem câu trả lời."
            ),
        ),
        "en": (
            "The store answered your warranty request",
            (
                "The store answered the warranty request in your order. "
                "Open your order to read the answer."
            ),
        ),
    },
    "invite_pickup": {
        "vi": (
            "Hàng trong đơn Tori của bạn đã có tại cửa hàng nhận",
            (
                "Hàng của bạn đã có tại cửa hàng nhận. "
                "Mở đơn hàng để chọn hoặc xem giờ nhận."
            ),
        ),
        "en": (
            "The goods of your Tori order are at the pickup store",
            (
                "Your goods are at the pickup store. "
                "Open your order to choose or check your pickup time."
            ),
        ),
    },
    "notify_shipped": {
        "vi": (
            "Một kiện hàng trong đơn Tori đã được gửi",
            (
                "Một kiện hàng trong đơn đã được gửi đi. "
                "Mở đơn hàng để xem mã vận đơn và ngày dự kiến."
            ),
        ),
        "en": (
            "A shipment of your Tori order has been sent",
            (
                "One shipment of your order is on its way. "
                "Open your order to see the tracking number and estimated date."
            ),
        ),
    },
    "notify_delivered": {
        "vi": (
            "Một kiện hàng trong đơn Tori đã được giao",
            "Một kiện hàng trong đơn đã được giao. Mở đơn hàng để xem chi tiết.",
        ),
        "en": (
            "A shipment of your Tori order was delivered",
            "One shipment of your order was delivered. Open your order for details.",
        ),
    },
    # A paid parcel that nobody took. A cash order has nothing to refund, so no such mail.
    "notify_returned": {
        "vi": (
            "Kiện hàng trong đơn Tori của bạn đã về cửa hàng",
            (
                "{ride}Một kiện hàng trong đơn không giao được và đã về cửa hàng. {money}"
                "Mở đơn hàng để xem chi tiết."
            ),
        ),
        "en": (
            "A shipment of your Tori order is back at the store",
            (
                "{ride}One shipment of your order could not be delivered and is back at "
                "the store. {money}Open your order for details."
            ),
        ),
    },
    # A simulated ride: no number to look up, and nobody carries the parcel.
    "notify_shipped_simulated": {
        "vi": (
            "Giao hàng mô phỏng cho đơn Tori của bạn đã bắt đầu",
            (
                "Giao hàng mô phỏng: một kiện hàng trong đơn đã rời cửa hàng trong bản mô "
                "phỏng, không có hàng thật trên đường. Mở đơn hàng để theo dõi."
            ),
        ),
        "en": (
            "The simulated delivery of your Tori order has started",
            (
                "Simulated delivery: one shipment of your order has left the store in a "
                "simulation, and no real parcel is on the road. Open your order to follow it."
            ),
        ),
    },
    "notify_delivered_simulated": {
        "vi": (
            "Giao hàng mô phỏng cho đơn Tori của bạn đã xong",
            (
                "Giao hàng mô phỏng: một kiện hàng trong đơn đã được đánh dấu là đã giao. "
                "Mở đơn hàng để xem chi tiết."
            ),
        ),
        "en": (
            "The simulated delivery of your Tori order is done",
            (
                "Simulated delivery: one shipment of your order was marked as delivered. "
                "Open your order for details."
            ),
        ),
    },
    "notify_fit_withdrawal": {
        "vi": (
            "Tori thu hồi xác nhận độ vừa trong đơn hàng của bạn",
            (
                "Chúng tôi đã thu hồi xác nhận độ vừa dùng cho: {names}.\n"
                "Lý do: {reason}\n"
                "Đừng tự lắp hoặc dùng tiếp phụ tùng theo xác nhận cũ. Cửa hàng cần kiểm tra "
                "trước: mở đơn hàng, rồi nhắn cửa hàng ở trang Hỗ trợ."
            ),
        ),
        "en": (
            "We withdrew a fit confirmation for your Tori order",
            (
                "We withdrew the fit confirmation used for: {names}.\n"
                "Reason: {reason}\n"
                "Do not fit or ride with the part on the strength of it. The shop needs to "
                "check first: open your order, then message the shop on the Support page."
            ),
        ),
    },
    # The withdrawal stopped an order that was still waiting for payment.
    "fit_not_accepted": {
        "vi": (
            "Đơn hàng Tori của bạn đã dừng vì thu hồi xác nhận độ vừa",
            (
                "Chúng tôi đã thu hồi xác nhận độ vừa dùng cho: {names}.\n"
                "Lý do: {reason}\n"
                "Đơn hàng chưa được xác nhận nên đã dừng lại. Đừng thanh toán lại cho đơn "
                "này. Mở đơn hàng để xem trạng thái, hoặc nhắn cửa hàng ở trang Hỗ trợ."
            ),
        ),
        "en": (
            "Your Tori order stopped: a fit confirmation was withdrawn",
            (
                "We withdrew the fit confirmation used for: {names}.\n"
                "Reason: {reason}\n"
                "The order was not confirmed, so it did not go ahead. Do not pay for it "
                "again. Open the order to see its status, or message the shop on the "
                "Support page."
            ),
        ),
    },
}
# Nobody took the parcel: after a first missed visit, and when it comes back.
missed_mail_text: dict[Locale, tuple[str, str]] = {
    "vi": (
        "Chúng tôi chưa giao được một kiện hàng trong đơn Tori của bạn",
        (
            "{ride}Lần giao đầu chúng tôi không gặp bạn. Chúng tôi sẽ giao thêm một lần "
            "nữa. {after}\n"
            "Mở đơn hàng để kiểm tra địa chỉ và số điện thoại. Nếu có gì sai hoặc bạn "
            "cần dặn thêm cho lần giao tới, hãy nhắn cửa hàng ở trang Hỗ trợ."
        ),
    ),
    "en": (
        "We could not deliver a shipment of your Tori order yet",
        (
            "{ride}We missed you on the first visit. We will try once more. {after}\n"
            "Open your order to check the address and phone number. If something is wrong "
            "or you want to add something for the next visit, message the shop on the "
            "Support page."
        ),
    ),
}
# What follows: a cash order, goods paid by card, or goods that cost nothing.
missed_again = {
    ("vi", "cash"): "Nếu vẫn không gặp, đơn hàng bị hủy và bạn không phải trả tiền.",
    ("vi", "free"): "Nếu vẫn không gặp, kiện hàng về cửa hàng.",
    ("vi", "card"): (
        "Nếu vẫn không gặp, kiện hàng về cửa hàng và tiền hàng được hoàn lại, trừ phí "
        "giao hàng."
    ),
    ("en", "cash"): (
        "If we miss you again, the order is cancelled and you have nothing to pay."
    ),
    ("en", "free"): "If we miss you again, the parcel goes back to the store.",
    ("en", "card"): (
        "If we miss you again, the parcel goes back to the store and its items are "
        "refunded, without the delivery fee."
    ),
}
not_delivered_text: dict[Locale, tuple[str, str]] = {
    "vi": (
        "Một kiện hàng trong đơn Tori của bạn không giao được",
        "{ride}{why} Chúng tôi sẽ không giao lại. {after} Mở đơn hàng để xem chi tiết.",
    ),
    "en": (
        "A shipment of your Tori order could not be delivered",
        "{ride}{why} We will not send it again. {after} Open your order for details.",
    ),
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
simulated_ride = {"vi": "Giao hàng mô phỏng: ", "en": "Simulated delivery: "}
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
    request = order.snapshot.get("request")
    return "en" if isinstance(request, dict) and request.get("locale") == "en" else "vi"


def deposit_text(order: Order, payment: Payment, locale: Locale) -> str:
    total, paid, rest = (
        f"{amount:,}".replace(",", "." if locale == "vi" else ",") + " ₫"
        for amount in (
            order.total_minor,
            payment.expected_minor,
            order.total_minor - payment.expected_minor,
        )
    )
    until = order.deadline.astimezone(local_time).strftime("%H:%M %d/%m/%Y")
    if locale == "en":
        return (
            f"Order total: {total}. Deposit paid: {paid}. Left to pay at the store: "
            f"{rest}. We hold the goods until {until}. If you cancel before pickup or do "
            "not come in time, you get the whole deposit back."
        )
    return (
        f"Tổng đơn hàng: {total}. Đã đặt cọc: {paid}. Còn trả tại cửa hàng: {rest}. "
        f"Cửa hàng giữ hàng đến {until}. Nếu bạn hủy trước khi nhận hoặc không đến kịp, "
        "bạn được hoàn lại toàn bộ tiền đặt cọc."
    )


def cash_door_text(db: Session, order: Order, payment: Payment, locale: Locale) -> str:
    goods = "\n".join(
        f"- {quantity} × {name}"
        for quantity, name in db.execute(
            select(OrderLine.quantity, OrderLine.name)
            .where(OrderLine.order_id == order.id)
            .order_by(OrderLine.name, OrderLine.sku)
        )
    )
    amount = f"{payment.expected_minor:,}".replace(",", "." if locale == "vi" else ",")
    if locale == "en":
        return (
            f"Order ID: {order.id}\nItems:\n{goods}\n"
            f"Total with delivery: {amount} ₫. Not paid yet: pay cash to the courier on "
            "delivery."
        )
    return (
        f"Mã đơn hàng: {order.id}\nSản phẩm:\n{goods}\n"
        f"Tổng cộng, gồm phí giao hàng: {amount} ₫. Bạn chưa thanh toán: hãy trả tiền mặt "
        "cho người giao khi nhận hàng."
    )


def render_message(message: MailMessage) -> tuple[str, str]:
    return message.subject, f"{message.body}\n\n{message.link}"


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
            body = escape(message.body).replace("\n", "<br>\n")
            link = escape(message.link)
            mail.add_alternative(
                f'<p>{body}</p><p><a href="{link}">{link}</a></p>',
                subtype="html",
                cte="quoted-printable",
            )
        except ValueError:
            raise MailRejected("Invalid SMTP message headers") from None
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
        title, text = render_message(message)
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
    when_str = f"{start_local:%H:%M}–{end_local:%H:%M} {start_local:%d/%m/%Y}"
    if booking.service_code == "test-ride":
        subject, body = test_ride_reminder_text(booking, store, when_str)
    else:
        names = service_names(db, booking)
        subject = "Nhắc lịch hẹn tại xưởng Tori / Tori workshop visit reminder"
        body = (
            f"Bạn có lịch hẹn {names['name_vi']} tại {store.name_vi} lúc {when_str} "
            "(giờ Việt Nam). Mở liên kết bên dưới để xem lịch hẹn.\n\n"
            f"Your {names['name_en']} visit at {store.name_en} is on {when_str} "
            "(Vietnam time). Open the link below to view your booking."
        )
    assessment = db.get(Assessment, booking.id) if booking.order_id is None else None
    if assessment is not None and db.get(User, assessment.principal) is None:
        body += (
            "\n\nBạn đặt lịch không cần tài khoản, nên liên kết chỉ mở được trên trình "
            "duyệt đã đặt lịch. Nếu dùng máy khác, hãy nhắn cửa hàng tại "
            f"{origin}/support để đổi giờ hoặc hủy.\n\n"
            "You booked without an account, so the link only opens in the browser you "
            "booked with. On another device, message the store at "
            f"{origin}/support to reschedule or cancel."
        )
    link = f"{origin}/workshop/bookings/{booking.id}"
    return MailMessage(email, job.kind, link, subject, body)


def test_ride_reminder_text(
    booking: Booking, store: Store, when_str: str
) -> tuple[str, str]:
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
    subject = "Nhắc lịch thử xe Tori / Tori test ride reminder"
    body = (
        f"Bạn có lịch thử xe {label_vi} tại {store.name_vi} lúc {when_str} "
        "(giờ Việt Nam). Mở liên kết bên dưới để xem, đổi giờ hoặc hủy lịch hẹn.\n\n"
        f"You have a test ride scheduled for {label_en} at {store.name_en} on "
        f"{when_str} (Vietnam time). Open the link below to view, reschedule, or cancel "
        "your booking."
    )
    return subject, body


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
    vi = f"Chuyến đạp chung “{ride.name_vi}”"
    en = f"The group ride “{ride.name_en}”"
    if ride.cancel_reason is not None:
        subject = "Chuyến đạp chung đã hủy / Group ride cancelled"
        body = (
            f"{vi} lúc {when} (giờ Việt Nam), xuất phát từ {store.name_vi}, đã bị "
            f"hủy.\nLý do: {ride.cancel_reason}\n\n"
            f"{en} on {when} (Vietnam time), from {store.name_en}, is cancelled.\n"
            f"Reason: {ride.cancel_reason}"
        )
    else:
        subject = "Chuyến đạp chung đã đổi / Group ride changed"
        body = (
            f"{vi} đã đổi giờ hoặc nơi xuất phát: {when} (giờ Việt Nam), từ "
            f"{store.name_vi}. Nếu bạn không đi được, hãy hủy đăng ký trước giờ xuất "
            "phát.\n\n"
            f"{en} has a new time or starting place: {when} (Vietnam time), from "
            f"{store.name_en}. If you cannot come, cancel your signup before it starts."
        )
    return MailMessage(user.email, ride_mail_kind, f"{origin}/rides", subject, body)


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
    subject, body = stock_mail_text["en" if alert.locale == "en" else "vi"]
    return MailMessage(
        alert.email,
        stock_mail_kind,
        origin + product_path(product, variant),
        subject.format(name=name),
        body.format(version=f"{name} ({options})" if options else name),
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
            locale = order_locale(order)
            subject, body = confirm_order_text[locale]
            payment = db.get(Payment, order.id)
            if payment is not None and payment.state == "deposit_paid":
                body = deposit_text(order, payment, locale) + "\n\n" + body
            elif (
                payment is not None
                and payment.method == "cash_delivery"
                and payment.state == "cash_due"
            ):
                body = f"{body}\n\n{cash_door_text(db, order, payment, locale)}"
            return MailMessage(email, "confirm_order", link, subject, body)
        text = order_mail(db, job, order)
        return None if text is None else MailMessage(email, job.kind, link, *text)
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
    if purpose in event_mail_text:
        texts = event_mail_text[purpose]
        known = job.payload.get("locale")
        # Both languages while the shop knows none.
        chosen: list[Locale] = [known] if known else ["vi", "en"]
        subject = " / ".join(texts[locale][0] for locale in chosen)
        which: dict[Locale, str] = {"vi": "", "en": ""}
        if trade_in := job.payload.get("trade_in_id"):
            asked = db.execute(
                select(TradeIn.requested_at, Store.name_vi, Store.name_en)
                .join(Store, Store.id == TradeIn.store_id)
                .where(TradeIn.id == UUID(trade_in))
            ).one_or_none()
            if asked is not None:
                # The start of its id; the trade-in page shows the same.
                number = trade_in[:8].upper()
                day = f"{asked.requested_at.astimezone(local_time):%d/%m/%Y}"
                which = {
                    "vi": f"Yêu cầu số {number}, gửi ngày {day}, "
                    f"cửa hàng {asked.name_vi}.\n",
                    "en": f"Request {number}, sent on {day}, {asked.name_en} store.\n",
                }
        body = "\n\n".join(which[locale] + texts[locale][1] for locale in chosen)
    else:
        subject, body = account_mail_text[purpose]
    if purpose in notices:
        link = f"{origin}{job.payload.get('path') or notices[purpose]}"
        return MailMessage(proof.email, purpose, link, subject, body)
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
    )


def refund_way(text: str, payment: Payment | None) -> str:
    """The texts name the card; money that came by bank transfer goes back that way."""
    if payment is None or payment.method != "bank_transfer":
        return text
    return text.replace("vào thẻ", "vào tài khoản ngân hàng").replace(
        "your card", "your bank account"
    )


def not_accepted_mail(
    db: Session, job: OutboxJob, order: Order, locale: Locale
) -> tuple[str, str] | None:
    """The mail about a parcel nobody took, or None once it is no longer true."""
    shipment = db.get(Shipment, UUID(job.payload["shipment_id"]))
    payment = db.get(Payment, order.id)
    if shipment is None or payment is None:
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
    words = {"ride": simulated_ride[locale] if ride else ""}
    if job.kind == "notify_missed":
        if shipment.status != "shipped":
            return None
        subject, body = missed_mail_text[locale]
        words["after"] = missed_again[locale, pays]
    else:
        if shipment.status not in ended:
            return None
        subject, body = not_delivered_text[locale]
        words["why"] = not_delivered_why[locale, job.payload["action"]]
        words["after"] = refund_way(not_delivered_money[locale, pays], payment)
    return subject, body.format(**words)


def order_mail(db: Session, job: OutboxJob, order: Order) -> tuple[str, str] | None:
    """Subject and text in the order's language, or None if no longer true."""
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
    locale = order_locale(order)
    if job.kind in ("notify_missed", "notify_not_delivered"):
        return not_accepted_mail(db, job, order, locale)
    ride = money = ""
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
        if shipment is None or shipment.status != shipment_mail_status[job.kind]:
            return None
        simulated = db.scalar(
            select(exists().where(DeliveryTrip.shipment_id == shipment.id))
        )
        if job.kind == "notify_delivered" and simulated:
            text = "notify_delivered_simulated"
        elif job.kind == "notify_returned":
            if simulated:
                ride = simulated_ride[locale]
            if db.scalar(
                select(
                    exists().where(
                        RefundUnit.unit_id == OrderUnit.id,
                        OrderUnit.shipment_id == shipment.id,
                    )
                )
            ):
                money = goods_refund[locale]
                money = refund_way(money, db.get(Payment, order.id))
    subject, body = order_mail_text[text][locale]
    return subject, body.format(
        names=", ".join(dict.fromkeys(names)),
        reason=job.payload.get("reason", ""),
        ride=ride,
        money=money,
    )


if __name__ == "__main__":
    main()
