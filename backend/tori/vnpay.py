"""VNPay sandbox 2.1.0: settings, signatures and the two server calls.

Read on 22 December 2026:
- payment link, IPN, codes: https://sandbox.vnpayment.vn/apis/docs/thanh-toan-pay/pay.html
- query and refund: https://sandbox.vnpayment.vn/apis/docs/truy-van-hoan-tien/querydr&refund.html
"""

import hashlib
import hmac
import os
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from ipaddress import ip_address
from typing import Any, Literal
from urllib.parse import parse_qsl, urlencode
from uuid import UUID, uuid4

import httpx

from tori.rates import local_time

sandbox = "https://sandbox.vnpayment.vn"
payment_page = f"{sandbox}/paymentv2/vpcpay.html"
transaction_api = f"{sandbox}/merchant_webapi/api/transaction"
version = "2.1.0"
# shortcut: the documented sample address; send the real one if VNPay ever checks it.
server_ip = "127.0.0.1"

# "review": VNPay says the bank took money but the payment is not final (04, 07),
# or the two codes contradict each other. Only VNPay or a person can settle that.
Outcome = Literal["paid", "failed", "open", "review"]


class NotSent(OSError):
    """The connection failed before VNPay could receive the request."""


class UnprovenNotFound(OSError):
    """The official host says "not found", but no valid signature proves it."""


class Rejected(Exception):
    """VNPay answered that it did not accept the request."""


@dataclass(frozen=True)
class Vnpay:
    tmn_code: str
    secret: str = field(repr=False)

    def sign(self, data: str) -> str:
        return hmac.new(self.secret.encode(), data.encode(), hashlib.sha512).hexdigest()

    def matches(self, data: str, signature: str) -> bool:
        return hmac.compare_digest(
            self.sign(data).encode(), signature.lower().encode(errors="replace")
        )


def vnpay_settings() -> Vnpay | None:
    """None leaves VNPay off. Any host but the sandbox stops the program."""
    host = os.environ.get("VNPAY_BASE_URL", "").strip().rstrip("/") or sandbox
    if host != sandbox:
        raise RuntimeError(f"VNPAY_BASE_URL must be empty or {sandbox}")
    code = os.environ.get("VNPAY_TMN_CODE", "").strip()
    secret = os.environ.get("VNPAY_HASH_SECRET", "").strip()
    # Eight letters or digits: with any other code VNPay refuses every payment.
    valid = re.fullmatch("[A-Za-z0-9]{8}", code)
    return Vnpay(code, secret) if valid and secret else None


def vnpay_checkout() -> Vnpay | None:
    """None also while new VNPay orders are paused; open ones are still settled."""
    paused = os.environ.get("VNPAY_PAUSED", "").strip() not in ("", "0")
    return None if paused else vnpay_settings()


def encode(params: dict[str, str]) -> str:
    """Sorted names, form encoding (space is "+"), as VNPay's samples build it."""
    # PHP, Java and .NET all encode "~"; Python alone leaves it.
    return urlencode(sorted(params.items())).replace("~", "%7E")


def stamp(moment: datetime) -> str:
    return moment.astimezone(local_time).strftime("%Y%m%d%H%M%S")


def client_ip(host: str | None) -> str:
    try:
        return str(ip_address(host or ""))
    except ValueError:
        return "127.0.0.1"


def payment_url(
    config: Vnpay,
    *,
    order_id: UUID,
    amount_minor: int,
    created: datetime,
    expires: datetime,
    locale: str,
    ip: str,
    return_url: str,
) -> str:
    query = encode(
        {
            "vnp_Version": version,
            "vnp_Command": "pay",
            "vnp_TmnCode": config.tmn_code,
            "vnp_Amount": str(amount_minor * 100),
            "vnp_CreateDate": stamp(created),
            "vnp_CurrCode": "VND",
            "vnp_IpAddr": ip,
            "vnp_Locale": "en" if locale == "en" else "vn",
            # Unaccented letters, digits and spaces only, as the documentation asks.
            "vnp_OrderInfo": f"Thanh toan don hang Tori {order_id.hex}",
            "vnp_OrderType": "other",
            "vnp_ReturnUrl": return_url,
            "vnp_ExpireDate": stamp(expires),
            "vnp_TxnRef": order_id.hex,
        }
    )
    return f"{payment_page}?{query}&vnp_SecureHash={config.sign(query)}"


def signed_params(config: Vnpay, query: str) -> dict[str, str] | None:
    """The vnp_ values of a call from VNPay, or None when the signature is wrong."""
    try:
        pairs = parse_qsl(query, keep_blank_values=True, max_num_fields=50)
    except ValueError:
        return None
    pairs = [(name, value) for name, value in pairs if name.startswith("vnp_")]
    params = dict(pairs)
    signature = params.pop("vnp_SecureHash", "")
    params.pop("vnp_SecureHashType", None)
    if len({name for name, _ in pairs}) != len(pairs):
        return None
    # VNPay's PHP sample signs empty values, its Java and C# samples leave them out.
    filled = {name: value for name, value in params.items() if value}
    return (
        params
        if any(config.matches(encode(form), signature) for form in (params, filled))
        else None
    )


def outcome(status: str, response: str | None = None) -> Outcome:
    """Read vnp_TransactionStatus, with vnp_ResponseCode when the call has one."""
    response = status if response is None else response
    if status == response == "00":
        return "paid"
    if "00" in (status, response) or response == "07":
        return "review"
    if status == "01":
        return "open"
    return "failed" if status == "02" else "review"


def transaction_number(value: str) -> bool:
    # As the staff form: no leading zero, so one number has one spelling.
    return value.isascii() and value.isdigit() and value[0] != "0"


def dong(value: str) -> int | None:
    """VNPay's amount is the VND amount times 100."""
    if not (value.isascii() and value.isdigit() and len(value) <= 12):
        return None
    amount, rest = divmod(int(value), 100)
    return None if rest else amount


@dataclass(frozen=True)
class Transaction:
    number: str
    kind: str
    status: str
    amount: str

    @property
    def amount_minor(self) -> int | None:
        return dong(self.amount)


# The documented checksum order of an answer; querydr adds two promotion fields.
signed_answer = [
    "ResponseId",
    "Command",
    "ResponseCode",
    "Message",
    "TmnCode",
    "TxnRef",
    "Amount",
    "BankCode",
    "PayDate",
    "TransactionNo",
    "TransactionType",
    "TransactionStatus",
    "OrderInfo",
]


class VnpayClient:
    def __init__(
        self, config: Vnpay, transport: httpx.BaseTransport | None = None
    ) -> None:
        self.config = config
        self.http = httpx.Client(timeout=10, transport=transport)

    def _call(
        self, command: str, request_id: str, fields: dict[str, str], number: str
    ) -> dict[str, str]:
        """`fields` are in the order in which the documentation signs them."""
        body = {
            "vnp_RequestId": request_id,
            "vnp_Version": version,
            "vnp_Command": command,
            "vnp_TmnCode": self.config.tmn_code,
            **fields,
        }
        body["vnp_SecureHash"] = self.config.sign("|".join(body.values()))
        if number:
            body["vnp_TransactionNo"] = number
        try:
            response = self.http.post(transaction_api, json=body)
            answer: Any = response.json() if response.status_code == 200 else None
        except (httpx.ConnectError, httpx.ConnectTimeout):
            raise NotSent("VNPay could not be reached") from None
        except (httpx.HTTPError, ValueError):
            raise OSError("VNPay did not answer") from None
        if not isinstance(answer, dict):
            raise OSError("VNPay did not answer")
        return {
            name: "" if value is None else str(value) for name, value in answer.items()
        }

    def _transaction(
        self, answer: dict[str, str], command: str, order_id: UUID, *extra: str
    ) -> Transaction:
        signed = "|".join(
            answer.get(f"vnp_{name}", "") for name in (*signed_answer, *extra)
        )
        if (
            not self.config.matches(signed, answer.get("vnp_SecureHash", ""))
            # The documentation marks the command as optional in an answer.
            or answer.get("vnp_Command", "") not in ("", command)
            or answer.get("vnp_TmnCode") != self.config.tmn_code
            or answer.get("vnp_TxnRef") != order_id.hex
        ):
            raise ValueError("Unexpected VNPay answer")
        return Transaction(
            answer.get("vnp_TransactionNo", ""),
            answer.get("vnp_TransactionType", ""),
            answer.get("vnp_TransactionStatus", ""),
            answer.get("vnp_Amount", ""),
        )

    def query(
        self, order_id: UUID, created: datetime, number: str = ""
    ) -> Transaction | None:
        """None when VNPay says, signed, that it does not know the reference."""
        answer = self._call(
            "querydr",
            uuid4().hex,
            {
                "vnp_TxnRef": order_id.hex,
                "vnp_TransactionDate": stamp(created),
                "vnp_CreateDate": stamp(datetime.now(UTC)),
                "vnp_IpAddr": server_ip,
                "vnp_OrderInfo": f"Truy van don hang Tori {order_id.hex}",
            },
            # Optional and not part of the documented checksum.
            number,
        )
        code = answer.get("vnp_ResponseCode")
        if code not in ("00", "91"):
            raise OSError("VNPay did not answer the query")
        promotion = ("PromotionCode", "PromotionAmount")
        try:
            found = self._transaction(answer, "querydr", order_id, *promotion)
        except ValueError:
            if code == "00":
                raise
            about = {
                "vnp_Command": "querydr",
                "vnp_TmnCode": self.config.tmn_code,
                "vnp_TxnRef": order_id.hex,
            }
            if any(answer.get(name) not in (None, "", about[name]) for name in about):
                raise OSError("VNPay answered about something else") from None
            raise UnprovenNotFound from None
        return found if code == "00" else None

    def refund(
        self,
        order_id: UUID,
        created: datetime,
        *,
        request_id: str,
        number: str,
        amount_minor: int,
        full: bool,
    ) -> Transaction:
        """Send one refund. Any other OSError than NotSent means: outcome unknown."""
        answer = self._call(
            "refund",
            request_id,
            {
                "vnp_TransactionType": "02" if full else "03",
                "vnp_TxnRef": order_id.hex,
                "vnp_Amount": str(amount_minor * 100),
                "vnp_TransactionNo": number,
                "vnp_TransactionDate": stamp(created),
                "vnp_CreateBy": "tori",
                "vnp_CreateDate": stamp(datetime.now(UTC)),
                "vnp_IpAddr": server_ip,
                "vnp_OrderInfo": f"Hoan tien don hang Tori {order_id.hex}",
            },
            "",
        )
        code = answer.get("vnp_ResponseCode")
        refused = code in ("02", "03", "91", "95", "97")
        if code != "00" and not refused:
            # 94: a refund is already being processed. 99: anything else.
            raise OSError("VNPay did not confirm the refund")
        try:
            sent = self._transaction(answer, "refund", order_id)
        except ValueError:
            if not refused:
                raise
            # Only a signed refusal proves that nothing was refunded.
            raise OSError("VNPay did not sign the refusal") from None
        if refused:
            raise Rejected(code)
        if (
            sent.kind not in ("02", "03")
            or not transaction_number(sent.number)
            or sent.number == number
        ):
            raise ValueError("VNPay did not describe a refund")
        return sent
