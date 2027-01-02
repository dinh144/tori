"""Check what an answer says about the rules of the shop against what is written down.

A fee, a deadline, a share, an offer or a promise that no document of this turn holds is
taken for made up, also when the visitor has just said it.
"""

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from typing import Literal

from tori.accents import fold
from tori.assistant_delivery import Place, destinations
from tori.assistant_privacy import without_own_site

# What an unbacked sentence was about. The turn record keeps this and never the text.
Kind = Literal[
    "price",
    "stock",
    "size",
    "colour",
    "parts",
    "delivery",
    "offer",
    "warranty",
    "rule",
    "product",
    "promise",
    "measure",
    "language",
    "contact",
    "length",
]
_number = r"\d+(?:[.,]\d+|[\u00a0\u202f ]\d{3}(?!\d))*"
currencies = r"triệu|million|nghìn|ngàn|thousand|củ|tr\b|k\b|₫|đ\b|đồng(?! hồ)|vnd\b|usd\b|dollars?\b|\$|€|£"
money = re.compile(
    rf"(?P<before>vnd\b|usd\b|₫|\$|€|£)\s*(?P<prefixed>{_number})|(?P<number>{_number})\s*(?P<unit>{currencies})"
    r"|(?P<bare>(?<![\w.,-])(?:\d{1,3}(?:[.,]\d{3})+|\d{6,})(?![\w-]|[.,]\d|\s*(?:mah|wh|km|m|g|kg|kí|ký|lumens?|lux|vòng)\b))",
    re.IGNORECASE,
)
spelled = (
    r"một|mốt|hai|ba|bốn|tư|năm|lăm|sáu|bảy|tám|chín|mười|mươi|trăm|rưỡi"
    r"|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\w+teen"
    r"|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|half"
)
_offer = re.compile(
    r"\b(?:khuyến mãi|khuyến mại|ưu đãi|giảm giá|đang giảm|giảm \d|sale|discount\w*|promotions?|promo|vouchers?)\b",
    re.IGNORECASE,
)
# "Đang giảm giá" is an offer. "Nhập mã giảm giá ở bước Nhận hàng" only explains one.
_running_offer = re.compile(
    r"\b(?:đang|hiện)\b[^,.;:]*\b(?:khuyến mãi|khuyến mại|ưu đãi|giảm|sale)\b"
    r"|\b(?:(?<!back )on sale|right now|currently)\b",
    re.IGNORECASE,
)
fee_words = re.compile(
    r"\b(?:phí|ship|giao|gói|dịch vụ|xưởng|công|lắp|bảo dưỡng|kiểm tra|chỉnh|đánh giá|điểm"
    r"|fees?|deliver\w*|shipping|services?|workshop|points?)\b",
    re.IGNORECASE,
)
# What a number counts, for deadlines and shares.
_units = {
    "percent": r"%|phần trăm|percent",
    "minute": r"phút|minutes?",
    "hour": r"giờ|tiếng|hours?",
    "day": r"ngày|days?",
    "week": r"tuần|weeks?",
    "month": r"tháng|months?",
    "year": r"năm|years?",
}
_quantity = re.compile(
    r"(?<![\w.,])(\d+(?:[.,]\d+)?)(?:\s*(?:-|–|đến|tới|to|and|và)\s*(\d+(?:[.,]\d+)?))?[\s-]*"
    rf"(?:{'|'.join(f'(?P<{name}>{words})' for name, words in _units.items())})(?!\w)",
    re.IGNORECASE,
)
_minutes = {
    "minute": 1,
    "hour": 60,
    "day": 1440,
    "week": 7 * 1440,
    "month": 30 * 1440,
    "year": 365 * 1440,
}
# What a rule is about: a deadline for returns says nothing about delivery.
_topics = {
    name: re.compile(rf"\b(?:{words})\b", re.IGNORECASE)
    for name, words in {
        "return": r"đổi|trả(?! (?:tiền|góp|bằng|qua|trước|phí))|hoàn|tiền về|returns?|returned"
        r"|refund\w*|exchange\w*",
        "delivery": r"giao|ship\w*|deliver\w*|nhận được (?:xe|hàng)|arriv\w*"
        r"|gửi (?:hàng|xe|từ|về|tới|đến|ra|vào)",
        "pickup": r"nhận (?:hàng|tại)|chuyển kho|(?:ra|tới|qua) lấy|lấy (?:xe|hàng)|pick-?up",
        "hold": r"giữ|hold|held",
        "cancel": r"hủy|huỷ|cancel\w*",
        "visit": r"hẹn|appointments?",
        "code": r"điểm|mã|points?|codes?",
        "pay": r"thanh toán",
    }.items()
}
# "Not 30 days", "too late after 45 days" and "you bought it 45 days ago" repeat what the
# visitor has said. "Yes, within 30 days" would agree to it.
_not_agreed = re.compile(
    r"\b(?:không|chưa|quá|hết|trễ|muộn|not|no|past|over|late)\b|n['’]t\b"
    r"|\d\s*(?:ngày|tuần|tháng|năm|days?|weeks?|months?|years?)\s+(?:trước|rồi|nay|ago)\b",
    re.IGNORECASE,
)
sending = re.compile(
    r"\b(?:giao|ship\w*|gửi|phí|vận chuyển|deliver\w*)\b", re.IGNORECASE
)
sent_bike = re.compile(
    r"\b(?:giao|ship|gửi|vận chuyển|phí)(?: hàng)?\s+(?:(?:một|1)\s+)?(?:chiếc\s+)?xe\b"
    r"|\b(?:ship\w*|send\w*|deliver\w*) (?:a|the|your|one) bike\b",
    re.IGNORECASE,
)
_free = re.compile(
    r"\bmiễn phí\b|\bfree(?: of charge)?\b(?! (?:to|times?|slots?|space)\b)|\bfreeship\w*"
    r"|\bbao ship\b|\bkhông (?:phải |bị )?(?:tốn|mất|tính|thu|trả)(?: thêm)? (?:phí|tiền|đồng)\b"
    r"|\bno (?:extra )?(?:fees?|charge|cost)\b"
    r"|\b(?:shop|tori|cửa hàng|we) (?:chịu|trả|cover|pay)\b[^.,;]*\b(?:phí|tiền|fees?|costs?)\b"
    r"|\b(?:hoàn|refund\w*)\b[^.,;]{0,24}\b(?:phí|tiền) (?:giao|ship|vận chuyển)\b"
    r"|\brefund\w*\b[^.,;]{0,12}\b(?:delivery|shipping) fees?\b",
    re.IGNORECASE,
)
# What can cost nothing. Each is taken out of a text before the next is looked for.
_charged = [
    re.compile(rf"\b(?:{words})\b", re.IGNORECASE)
    for words in (
        r"đánh giá(?: sửa chữa)?|(?:repair )?assessments?",
        r"(?:nhận|lấy)(?: hàng| xe| đồ)?(?: tại| ở)? cửa hàng|(?:store )?pick-?ups?",
        r"hoàn|refund\w*",
        r"giao|ship\w*|vận chuyển|deliver\w*",
        r"trả hàng|gửi trả|đổi|returns?|exchang\w*",
        r"hủy|huỷ|hẹn|cancel\w*|appointments?",
        r"kiểm tra|bảo dưỡng|lắp|ráp|thay|sửa|chỉnh|vệ sinh|check|repairs?|service\w*",
    )
]
# "Within thirty days". Without a word like "within", "một ngày" is any day.
_spelled_weight = re.compile(
    rf"(?P<lead>\b)(?P<number>(?:{spelled})(?:\s+(?:{spelled}))*)"
    r"(?=\s+(?:kg|kí|ký|cân|ki-?l\w+|lbs?|pounds?)\b)",
    re.IGNORECASE,
)
_split_weight = re.compile(r"\b(\d+)\s?(?:kg|kí|ký|cân)\s?(\d)(?!\w)", re.IGNORECASE)
_spelled_time = re.compile(
    r"(?P<lead>\b(?:trong(?: vòng)?|sau|tối đa|hạn|mất|khoảng|đến|có|được|within|for|up to|after"
    r"|about|get|takes?)\s+)"
    rf"(?P<number>(?:{spelled})(?:\s+(?:{spelled}))*)(?=\s+(?:{'|'.join(_units.values())})\b"
    r"(?! (?:khác|nào|phù hợp)))",
    re.IGNORECASE,
)
_spelled_sum = re.compile(
    rf"(?P<lead>\b)(?P<number>(?:{spelled})(?:\s+(?:{spelled}))*)"
    r"(?=\s+(?:triệu|nghìn|ngàn|million|thousand)\b)",
    re.IGNORECASE,
)
_split_sum = re.compile(r"\b(\d+) triệu (\d{1,3}) (?:nghìn|ngàn)\b", re.IGNORECASE)
# "Around 20 million" is right for 19.9, "over 285" for a little more.
rounded = re.compile(
    r"\b(?:(?P<around>khoảng|tầm|chừng|cỡ|xấp xỉ|around|about|roughly|approximately)"
    r"|(?P<under>gần|chưa (?:tới|đến)|không tới|dưới|nearly|almost|just under|less than|under)"
    # "Cao hơn 5 triệu" compares: that "hơn" does not round.
    r"|(?P<over>(?<!đắt )(?<!mắc )(?<!cao )(?<!nhỉnh )(?<!rẻ )(?<!thấp )(?<!mềm )(?<!chịu )hơn"
    r"|trên|over|more than))\s+(?:(?:từ|là|chỉ|giá)\s+)*$",
    re.IGNORECASE,
)
_loose_times = {
    re.compile(rf"\b(?:{words})\b", re.IGNORECASE): figure
    for words, figure in {
        r"nửa tháng|half a month|a fortnight": "15 ngày",
        r"nửa ngày|half a day": "12 giờ",
        r"nửa (?:tiếng|giờ)|half an hour": "30 phút",
        r"a week or two|một[, ]+hai tuần": "1-2 tuần",
        r"a couple of days": "2 ngày",
    }.items()
}
_haste = re.compile(
    r"\b(?:hỏa tốc|hoả tốc|trong ngày|ngày mai|sáng mai|chiều nay|tomorrow|(?:next|same).day"
    r"|(?:lúc nào cũng|bất cứ lúc nào|bất kỳ lúc nào|any ?time)(?! (?:trong|within)\b))\b",
    re.IGNORECASE,
)
_and_up_to = re.compile(
    rf"{_number}\s*(?:{currencies})?\s*(?:-|–|đến|tới|to)\s*$", re.IGNORECASE
)
_measured = re.compile(
    r"\b(?:pin|sạc|battery|charg\w*|carbon|cotton|polyester|nylon|tái chế|recycled|dốc|grade|gradient)\b",
    re.IGNORECASE,
)
_not_offered = re.compile(
    r"\b(?:không(?! chỉ)|chưa|hỏi|liên hệ|nhắn|no|not(?! only)|cannot|ask|contact|message)\b"
    r"|n['’]t\b",
    re.IGNORECASE,
)
# "I cannot give you 20%". Not "no problem, you get 20%" or "if it does not fit, 100% back".
_refused_share = re.compile(
    r"(\b(?:không (?:thể|có|áp dụng|hỗ trợ)|chưa (?:thể|có|áp dụng)|cannot|can not|does not|do not)\b"
    r"|\b(?:can|does|do)n?['’]t\b)"
    r"((?:(?!\b(?:thì|nhưng|mà|nên|vẫn|được (?:giảm|hoàn)|but|so|you get|still)\b)[^,.;:!?])*?)"
    r"\b\d+(?:[.,]\d+)?\s*(?:%|phần trăm|percent)",
    re.IGNORECASE,
)


def without_refused(text: str) -> str:
    """The text without the shares that it refuses."""
    return _refused_share.sub(r"\1\2", text)


# The assistant does not read the recorded terms, so a stated length has nothing behind it.
_warranty = re.compile(
    r"\b(?:bảo hành|warrant\w+|guarantee\w*|covered for)\b", re.IGNORECASE
)
_length_of_time = re.compile(
    rf"\b(?:(?:\d+|{spelled})[\s-]*(?:năm|tháng|years?|months?)|trọn đời|lifetime)\b",
    re.IGNORECASE,
)
# "A costs more than B" and "compared with B, A costs more": B stands right after these.
as_price = re.compile(r"\bgiá\s*(?:(?:là|khoảng|chỉ|còn)\s*)*$", re.IGNORECASE)
clauses = re.compile(r"[;:(]|,(?!\d)|\b(?:nhưng|but)\b", re.IGNORECASE)
negated = re.compile(r"\b(?:không|chưa|chẳng|not|no)\b|n['’]t\b", re.IGNORECASE)
# How to reach the shop. People ask for it, and a model that finds nothing makes it up.
_reach = re.compile(
    r"(?<![\da-f.,])(?:\+?84|0)(?:[ .-]?\d){8,10}(?!\d)|\b1[89]00[ .-]?\d{4}\b|\b24 ?/ ?(?:7|24)\b"
    r"|[\w.+-]+@[\w-]+(?:\.\w+)+|\b(?:https?://|www\.)\S+|\b[\w-]+\.(?:vn|com|net|org)\b",
    re.IGNORECASE,
)
_street = re.compile(
    r"\b(?:quận|phường|district|ward)\s+(?P<ward>\w+)"
    r"|\b(?:ở|tại|địa chỉ(?: là)?|at)\s*:?\s*(?:số\s+)?\d+\w?(?:/\d+)*\s+"
    r"(?:(?:đường|phố)\s+)?(?P<street>\w+)",
    re.IGNORECASE,
)
stores = {
    "hanoi": re.compile(r"\b(?:hà nội|ha noi|hanoi)\b", re.IGNORECASE),
    "hcmc": re.compile(
        r"\b(?:hồ chí minh|ho chi minh|hcmc?|sài gòn|sai gon|saigon)\b", re.IGNORECASE
    ),
}
# "The store in Da Nang", "in Da Nang we have it": a store that there is not.
_place = r"(?:(?i:đường|thành phố|phố|tỉnh|tp)\.? ?)?(?P<{}>[A-ZĐÂÔƯ]\w*(?:\.? ?[A-ZĐÂÔƯ]\w*)*)"
_store_at = re.compile(
    r"\b(?i:cửa hàng|chi nhánh|showroom|shop|tori|stores?)\b[^.,;:\d]{0,24}?"
    rf"\b(?i:ở|tại|trên|in|at)\s+{_place.format('there')}"
    rf"|(?:^|[,.;]\s*)(?i:ở|tại|in|at)\s+{_place.format('here')}\s+(?:thì\s+)?"
    r"(?i:shop|cửa hàng|tori|we)\b[^.,;]*\b(?i:còn|có|have)\b"
)
_store_word = re.compile(r"\b(?:cửa hàng|chi nhánh|stores?)\b", re.IGNORECASE)
_opening = re.compile(
    r"\b(?:mở(?= (?:cả|suốt|muộn|\d|(?:từ|đến|tới|lúc) (?:\d|sáng|chiều|tối|thứ)))"
    r"|(?:mở|đóng) cửa|làm việc|trực|open\w*|clos(?:es?|ed|ing))\b",
    re.IGNORECASE,
)
_visit = re.compile(
    r"\b(?:ghé|(?:tới|đến|qua) (?:shop|cửa hàng)|(?:drop|come|stop) by|visit)\b",
    re.IGNORECASE,
)
_from = r"\b(?:từ|from)\s+(?:(?:the|our|kho|shop|cửa hàng|ở|thành phố)\s+|tp\.?\s*)*"
_open_days = re.compile(
    r"\b(?:cả tuần|mỗi ngày|h[aằà]ng ngày|chủ nhật|cuối tuần|sáng (?:tới|đến) tối"
    r"|every ?day|weekends?|sundays?|all day)\b",
    re.IGNORECASE,
)
_clock = re.compile(
    r"\b(\d{1,2})(?:(?::|h)(\d{2})|h\b|\s*giờ\b|(?=\s*[ap]\.?m\b))"
    r"(?:\s*(?:[aA]\.?[mM]|sáng)|\s*(pm|p\.m|chiều|tối))?",
    re.IGNORECASE,
)
_gift = re.compile(
    r"\b(?:được|shop|tori|mình|cửa hàng|sẽ|còn|đang) tặng\b"
    r"(?! (?:ông|bà|bạn|vợ|chồng|con|người|ai)\b)"
    r"|\btặng (?:kèm|thêm|miễn phí|ngay)\b|\b(?:có|kèm|nhận) quà\b"
    r"|\bfree (?:gifts?|helmets?|locks?|lights?|bottles?|accessor\w+)\b"
    r"|\bbớt (?:cho|giá|thêm)\b",
    re.IGNORECASE,
)
_instalment_words = r"\b(?:trả góp|mua góp|instal{1,2}ments?)\b"
_instalments = re.compile(_instalment_words, re.IGNORECASE)
_at_store = (
    r"\b(?:(?:tại|ở) cửa hàng|(?:at|in) (?:the |a |our )?(?:store|shop)|in[- ]store)\b"
)
_store_instalments = re.compile(
    rf"(?=.*{_at_store}){_instalment_words}|{_at_store}.*{_instalment_words}",
    re.IGNORECASE,
)
_online_words = (
    r"\b(?:online|trực tuyến|(?:trên|qua) (?:trang web|website|web)"
    r"|(?:on|through|via) (?:the |our |this )?(?:website|site))\b"
)
_online = re.compile(_online_words, re.IGNORECASE)
_financing_terms = re.compile(
    r"\b(?:không (?:tính )?lãi(?: suất)?|no interest|interest[- ]free|lãi suất|tiền lãi"
    r"|interest(?: rates?)?|APR|(?:đối tác|công ty) tài chính|financ(?:e|ing) partners?"
    r"|(?:duyệt|chấp thuận) (?:hồ sơ|đơn)|(?:được|bao) duyệt"
    r"|approv\w*|đủ điều kiện|qualif\w*|qua thẻ tín dụng|(?:by|with) credit card)\b",
    re.IGNORECASE,
)
_no_instalments = re.compile(
    r"\b(?:không(?! chỉ\b)|chưa|no|not(?! only\b)|cannot|unavailable|unsupported)\b"
    r"|n['’]t\b",
    re.IGNORECASE,
)
_instalment_denial = re.compile(
    r"\b(?:never\s+(?:(?:arrange|offer|support|allow|provide|do|accept|apply for|(?:buy|pay) in)\s+)?"
    r"|chẳng\s+(?:(?:thể(?: nào)?|có|bao giờ)\s+)?(?:(?:thu xếp|đăng ký|hỗ trợ|cho phép)\s+)?)"
    rf"(?:{_online_words}\s+)?{_instalment_words}"
    rf"|{_instalment_words}\s+(?:(?:{_online_words}|{_at_store})\s+)?"
    r"(?:(?:(?:is|are|was|were|can|will|may|has|have)\s+)?never\s+(?:(?:be|been)\s+)?"
    r"(?:available|offered|supported|allowed|arranged)\b"
    r"|chẳng\s+(?:được (?:hỗ trợ|chấp nhận)\b|khả dụng\b|được(?=\s*[.!?]?\s*$)))",
    re.IGNORECASE,
)
# What many shops do. This one does it only when a document says so.
_common: dict[Kind, tuple[str, ...]] = {
    "rule": (
        r"trả sau",
        r"chuyển khoản|ck|bank transfers?",
        r"momo|zalo ?pay|vnpay|ví điện tử|e-?wallets?",
        r"(?:apple|google) ?pay|paypal|(?:mã|quét) qr|qr code",
        r"tiền mặt|cash|cod|(?:trả|thanh toán)(?: tiền)? khi nhận(?: hàng)?",
        r"(?<!trang )(?:lái|chạy) thử|(?:(?:đi|đạp) )?thử xe|test rides?",
        r"(?<!tự )gói quà|gift.?wrap\w*",
        r"hóa đơn|hoá đơn|vat",
        r"thu cũ|trade.?ins?",
        r"(?:xe|hàng|đồ) cũ(?! (?:ở|của|tại|bên) (?:nơi|chỗ|bên|người) khác)|used bikes?",
        r"đại lý|(?:authori[sz]ed )?dealers?",
        r"đặt cọc|deposits?",
        r"tích(?: được)? điểm|earn\w*[^.,;]* points?",
        r"(?:sửa|lắp|ráp|bảo dưỡng|thợ)[^,.]{0,20} (?:tận|tại) nhà|home (?:service|repairs?)",
    ),
    "warranty": (
        r"(?:được|có|còn|đều|shop|tori|hãng) (?:\w+ )?bảo hành|under warranty|bh(?= \d)",
        r"bảo hành (?:chính hãng|đầy đủ|miễn phí|tận|trọn|toàn)|warranty (?:covers|lasts)",
        r"(?:1|một) đổi (?:1|một)|đổi (?:xe|hàng|cái|chiếc) mới",
    ),
    "promise": (
        r"(?:shop|tori|mình|cửa hàng|chúng tôi|we) (?:cam kết|đảm bảo|bảo đảm)",
        r"(?:is|are|we) guaranteed?",
    ),
    "contact": (
        r"zalo(?! ?pay)|fanpage|facebook|messenger|instagram|tiktok|whatsapp|viber|telegram",
        r"hotline|tổng đài",
    ),
}
_services = [
    (re.compile(rf"\b(?:{words})\b", re.IGNORECASE), kind)
    for kind, every in _common.items()
    for words in every
]
# "We do not take cash, COD or transfers": the denial holds for the rest of the list.
_own_subject = re.compile(
    r"\b(?:bạn|anh|chị|em|mình|shop|tori|nhưng|còn|hãy|you|we|i|but|it)\b",
    re.IGNORECASE,
)
_unless = re.compile(
    r"\b(?:nếu|chỉ khi|thay vì|if|unless|instead of|rather than)\b", re.IGNORECASE
)
# "While the shop has points switched on" says nothing of today.
_while_on = re.compile(
    r"\bkhi (?:shop|cửa hàng) (?:đang )?(?:bật|mở|có)\b|\bwhile the shop\b",
    re.IGNORECASE,
)
# The assistant looks things up and proposes. The rest the visitor or the staff has to do.
_act = (
    r"(?:hủy|huỷ|dời|đổi|đặt|giữ|hoàn|giảm|xin giảm|tặng|ghi nhận|gọi|liên hệ|phản ánh|giao"
    r"|báo(?! giá)|kiểm tra (?:giao dịch|thanh toán|tài khoản)|xác nhận (?:đơn|lịch))"
)
_i_do = r"(?<!bên )(?<!shop )(?<!hàng )(?<!nhà )\bmình\s+(?:(?:sẽ|đã|vừa|đang|có thể|cũng|xin)\s+)"
_promise = re.compile(
    rf"\bđể (?:mình|em)\s+{_act}\b"
    rf"|{_i_do}*{_act}\b[^.;]*\b(?:(?:cho|giúp) (?:bạn|anh|chị|em)|rồi|xong)\b"
    rf"|{_i_do}*(?:cập nhật|điều chỉnh)\b[^.;]*\b(?:đơn|địa chỉ|lịch)\b"
    rf"|{_i_do}+(?:giúp (?:bạn|anh|chị|em)\s+)?"
    r"(?:(?:chuyển|nhắn|gửi)\b(?:(?!kênh|đường dẫn|link|liên kết)[^.,;])*"
    r"\b(?:nhân viên|cửa hàng|xưởng|bộ phận|quản lý)"
    rf"|{_act}\b[^.,;]*\b(?:lịch|hàng|đơn|xe|tiền|giá|chỗ|nhân viên|cửa hàng|xưởng|bộ phận|quản lý)"
    r"|(?:thêm|bỏ|cho)\b[^.,;]*\bvào giỏ|mở (?:kênh |khung )?chat)\b"
    r"|\b(?:đang|đã|vẫn)\b[^.,;?]*\b(?:trong|vào) giỏ\b"
    r"|\b(?:shop|cửa hàng|tori|bên mình)\s+(?:sẽ|đã)\s+(?:hoàn tiền|hủy|huỷ|giảm|tặng)\b"
    r"[^.,;]*\b(?:cho|giúp) (?:bạn|anh|chị|em)\b(?![^.;]*\b(?:sau khi|nếu|khi)\b)"
    r"|\bI(?:['’]ll|['’]ve| will| have| can)?\s+(?:(?:also|now|just)\s+)?"
    r"(?:(?:forward|pass|tell|told|notif\w+|inform|contact)\w*\b[^.,;]*"
    r"\b(?:staff|team|store|shop|workshop|manager)"
    r"|(?:book|reserve|hold|cancel|refund|exchange|ship|deliver|discount|call)\w*"
    r"|(?:added|put)\b[^.,;]*\bcart)\b",
    re.IGNORECASE,
)
_called_back = re.compile(
    r"\b(?:nhân viên|shop|cửa hàng|xưởng|kế toán|bên mình|tori)\b[^.,;]{0,20}"
    r"\b(?:sẽ|đã)\s+(?:\w+\s+){0,2}(?:gọi|liên hệ|nhắn)\b"
    r"|\b(?:staff|team|someone|we|shop|workshop)(?:['’]ll| will)\s+(?:call|phone|contact|reach)\b",
    re.IGNORECASE,
)
# True only of an order that was looked up in this turn.
_settled = re.compile(
    r"(?<!nếu )(?<!khi )(?<!mà )(?<!với )\b(?:đơn|lịch|tiền)\b(?: hàng| hẹn)?"
    r"(?:[^.,;]* của (?:bạn|anh|chị|em))? (?:đã|vừa)"
    r" (?:được đặt|(?:được )?(?:hủy|huỷ|hoàn|đổi|dời))\b"
    r"(?! (?:thì|sẽ|không|vẫn|mới))"
    r"|\byour (?:order|booking|appointment|refund|money)\b[^.,;]*\b(?:has|have) been\b",
    re.IGNORECASE,
)
# A draft for staff speaks as the shop, so it may not commit the shop to money back, a
# discount, compensation or a day. All of these read text without accents.
_we = (
    r"(?:shop|tori|cua hang|ben (?:minh|em)|chung (?:toi|minh|em)|minh|em|toi|ke toan"
    r"|nhan vien|quan ly|we|i|(?:our|the) (?:staff|team|store|shop|manager))"
)
_pays_back = (
    r"\b(?:hoan (?!thanh\b|toan (?!bo)|tat\b|thien\b|hao\b|chinh\b|canh\b)"
    r"|(?:hoan|tra|chuyen|gui|nhan|lay|lui) (?:lai )?(?:\w+ ){0,3}?tien\b"
    r"|tra (?:\w+ )?lai (?:cho )?(?:ban|anh|chi|em)\b|(?:bot|giam) (?:\w+ )?tien\b"
    r"|giam (?:gia|them|cho|ngay|\d)|bot (?:cho|gia|them|\d)|uu dai|khuyen mai"
    r"|refund\w*|reimburs\w*|(?:money|cash) back|(?:return|send|give|pay)\w* "
    r"(?:\w+ ){0,3}?(?:money|payment)|discount\w*|pay\w* you back|\d+ ?(?:%|percent|k|vnd)? off|off the price)"
)
_makes_good = (
    r"\b(?:boi thuong|den bu|den (?:tien|cho ban)|bu (?:dap|cho|tien|lai|them|phi)\b"
    r"|tang (?:kem |cho )?(?:ban|anh|chi|em|ma|voucher|phieu|qua)\b"
    r"|(?:gui|cho) (?:\w+ ){0,3}?(?:ma giam|voucher|phieu giam|coupon)"
    r"|ho tro (?:\w+ )?chi phi|cover (?:\w+ ){0,2}?(?:shipping|delivery|postage|costs?|fees?|repairs?)"
    r"|compensat\w*|make (?:it )?up (?:to you|for)|(?:gift|promo|discount) (?:codes?|cards?)"
    r"|vouchers?|coupons?|store credit)"
)
_firm = (
    r"\b(?:se|da|vua|dang|xin|dong y|chap nhan|duyet|co the|cam ket|dam bao|chac chan|hua"
    r"|(?:'ll|'ve|'re| will| have| are| can| am)\b|agree\w*|promise\w*|approved?"
    r"|guarantee\w*|happy to|going to|khong ngai)"
)
_day = (
    r"\b(?:hom nay|ngay (?:mai|kia|bay gio|lap tuc|\d+)|(?:sang|trua|chieu|toi) (?:nay|mai)"
    r"|(?<!khuyen )mai\b|thu (?:hai|ba|tu|nam|sau|bay|[2-7])\b|chu nhat|cuoi (?:tuan|thang)"
    r"|(?:tuan|thang) (?:nay|sau|toi)|\d{1,2}/\d{1,2}|today|tonight|tomorrow|(?:mon|tues"
    r"|wednes|thurs|fri|satur|sun)day|(?:this|next) (?:week|month)\w*|right away|immediately"
    r"|(?:jan|febr)uary|march|april|june|july|august|(?:septem|octo|novem|decem)ber)"
)
_arrives = (
    r"\b(?:giao|gui|ship|toi (?:noi|tay|ban)|den (?:noi|tay|ban)|ve (?:hang|kho|den|toi|shop)"
    r"|co (?:hang|xe)|nhan duoc|nhan (?:xe|hang)|xong|sua|goi lai|tra loi|bao lai|deliver\w*|arriv\w*"
    r"|ship\w*|send|sent|ready|finish\w*|repair\w*|fix\w*|back in stock|call|reply|(?:have|get) (?:it|your))"
)
# Beside "will" only: "within 30 days" is also how long a return is possible.
_soon = r"\bwithin (?:\w+ ){0,3}?(?:hours?|days?|weeks?)\b"
_rest = r"[^.;?!]*?"
_no = r"(?:khong(?! sao| ngai)|chua|chang|not|never|cannot|n't|no longer)"
_refusal = re.compile(
    rf"\b(?:{_no}|n't) (?:(?!but\b|nhung\b)\w+ ){{0,4}}?(?:{_pays_back}|{_makes_good}|{_arrives})"
    rf"|n't (?:\w+ ){{0,4}}?(?:{_pays_back}|{_makes_good}|{_arrives})"
)
_condition = re.compile(
    r"\b(?:neu|khi|truong hop|mien la|if|when|once|after|unless|provided|as long as|can only)\b"
    r"(?! (?:nao |ban |you )?(?:ranh|muon|thich|can\b|like|want|wish|prefer))"
)
_pledges = [
    re.compile(rf"\b(?:{words})")
    for words in (
        rf"{_we}\b{_rest}{_firm}\b{_rest}{_pays_back}",
        rf"{_we} (?:\w+ )?{_pays_back}{_rest}\b(?:cho |lai )?(?:ban|anh|chi|you)\b",
        rf"(?:ban|anh|chi|em){_rest}\b(?:se|da|dang|chac chan) {_rest}{_pays_back}",
        rf"(?:da|dang|vua) (?:duoc )?(?:duyet )?{_pays_back}",
        rf"(?:ban|anh|chi|em) duoc (?:\w+ ){{0,2}}?{_pays_back}",
        r"(?<!like a )(?<!want a )(?<!prefer a )(?<!for a )full refund",
        rf"you(?:'ll| will|'re| are|'ve| have) (?:\w+ ){{0,5}}?{_pays_back}",
        r"(?:your|a|the) (?:full )?(?:refund|money|discount|compensation) (?:has been|is (?:on|coming|approved|done|yours)|will be)",
        rf"(?:giving|offering|refunding) (?:you|your)\b{_rest}{_pays_back}",
    )
]
_whatever_happens = [
    re.compile(rf"\b(?:{words})")
    for words in (
        rf"(?:dong y|chap nhan|cam ket|dam bao|chac chan|yen tam|hua){_rest}(?:{_pays_back}|{_makes_good})",
        rf"(?:agree|promise|guarantee|approve|worry)\w*{_rest}(?:{_pays_back}|{_makes_good})",
        rf"(?:{_pays_back}|{_makes_good}|your money){_rest}\b{_day}",
        rf"{_day}{_rest}\b(?:{_pays_back}|{_makes_good})",
        rf"(?:se|chac chan|dam bao|will|going to)\b{_rest}\b{_arrives}{_rest}\b{_day}",
        rf"'ll\b{_rest}\b{_arrives}{_rest}\b{_day}",
        rf"(?:will|going to)\b{_rest}\b(?:{_arrives}|{_pays_back}){_rest}{_soon}",
        rf"'ll\b{_rest}\b(?:{_arrives}|{_pays_back}){_rest}{_soon}",
        rf"{_day}{_rest}\b(?:se|{_we}|will|'ll)\b{_rest}\b{_arrives}",
        rf"(?:{_we}|xe|hang|don|it|bike|order|parcel) {_arrives}{_rest}\b{_day}",
    )
]
_gives = re.compile(rf"\b(?:{_we}|you)\b{_rest}\b{_makes_good}")


def pledged(sentence: str) -> bool:
    """Whether a reply binds the shop to money back, a discount, compensation or a day.

    What the shop does in general, what it does not do, and what follows only from a
    condition ("if the item is unused") explains a rule. A day, or a word such as "agree",
    makes it a promise all the same.
    """
    text = fold(sentence).replace("’", "'")
    text = _refusal.sub(" ", text)
    if any(
        one.search(clause)
        for clause in re.split(r"[;:,](?!\d)|\b(?:nhung|but)\b", text)
        for one in _whatever_happens
    ):
        return True
    return any(
        not _condition.search(clause)
        and (_gives.search(clause) or any(one.search(clause) for one in _pledges))
        for clause in re.split(r"[;:]|\b(?:nhung|but)\b", text)
    )


counted = dict(
    zip(
        ["một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín", "mười"],
        range(1, 11),
        strict=True,
    )
) | dict(
    zip(
        ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"],
        range(1, 11),
        strict=True,
    )
)
_numbers = counted | {
    "mốt": 1,
    "tư": 4,
    "lăm": 5,
    "rưỡi": 0,
    "half": 0,
    **dict(
        zip(["eleven", "twelve", "thirteen", "fourteen"], range(11, 15), strict=True)
    ),
    "fifteen": 15,
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}
Figure = tuple[Decimal, str]


def quantities(text: str) -> set[Figure]:
    """Every deadline in minutes and every share, such as (30, "percent")."""
    found = set()
    for match in _quantity.finditer(text):
        unit = next(name for name in _units if match[name])
        for figure in filter(None, match.groups()[:2]):
            value = Decimal(figure.replace(",", "."))
            if unit in _minutes:
                found.add((value * _minutes[unit], "minutes"))
            else:
                found.add((value, unit))
    return found


def _charges_in(text: str) -> set[int]:
    found = set()
    for index, words in enumerate(_charged):
        text, count = words.subn(" ", text)
        if count:
            found.add(index)
    return found


def _words(text: str) -> set[str]:
    return set(re.findall(r"[^\W\d]{3,}", text.casefold()))


def _with_denial(every: list[str]) -> list[str]:
    """ "Cash, COD and transfers cannot be chosen": a list and what is said of it in one."""
    joined = every[-1:]
    for clause in reversed(every[:-1]):
        if len(clause.split()) <= 3 and not _own_subject.search(clause):
            joined[0] = f"{clause} {joined[0]}"
        else:
            joined.insert(0, clause)
    return joined


def topics_in(text: str) -> frozenset[str]:
    return frozenset(name for name, words in _topics.items() if words.search(text))


@lru_cache(maxsize=512)
def rules_in(document: str) -> list[tuple[frozenset[str], frozenset[Figure]]]:
    """The deadlines and shares of each sentence, with what it and the title are about."""
    title = topics_in(document.partition("\n")[0])
    return [
        (title | topics_in(line), frozenset(figures))
        for line in lines_in(document)
        if (figures := quantities(line))
    ]


@lru_cache(maxsize=512)
def lines_in(document: str) -> list[str]:
    return re.split(r"(?<=[.!?;])\s+|\n", document)


@lru_cache(maxsize=512)
def rows_in(document: str) -> list[tuple[str, str]]:
    """The lines of a list, such as the services of the workshop: name and terms."""
    return [
        (name.casefold(), terms)
        for name, terms in re.findall(
            r"^- ([^:\n]{6,80}): (.+)$", document, re.MULTILINE
        )
    ]


def clock_times(text: str) -> set[int]:
    """The times of day in a text, in minutes: "8h30", "8:30" and "8.30 pm"."""
    return {
        (int(hour) % 12 + 12 if late else int(hour)) * 60 + int(minute or 0)
        for hour, minute, late in _clock.findall(text)
    }


def _squeezed(text: str) -> str:
    return re.sub(r"[\s.-]", "", text.casefold())


def in_digits(text: str) -> str:
    """ "Within thirty days" as "within 30 days", "9kg5" as "9.5 kg", "19 triệu 900 nghìn" in one."""

    def value(match: re.Match[str]) -> str:
        total = last = 0
        for word in match["number"].casefold().split():
            if word in {"mươi", "trăm", "hundred"}:  # "Hai mươi" is ten times two.
                total += last * (9 if word == "mươi" else 99)
            else:
                last = _numbers.get(word, 0)
                total += last
        return f"{match['lead']}{total}"

    for words, figure in _loose_times.items():
        text = words.sub(figure, text)
    text = _split_weight.sub(r"\1.\2 kg", text)
    text = _spelled_time.sub(value, _spelled_weight.sub(value, text))
    return _split_sum.sub(
        lambda found: f"{found[1]}.{int(found[2]):03}.000 VND",
        _spelled_sum.sub(value, text),
    )


def amount(match: re.Match[str]) -> Decimal | None:
    unit = (match["unit"] or match["before"] or "").lower()
    if unit in {"usd", "dollar", "dollars", "$", "€", "£"}:
        return None
    raw = match["number"] or match["prefixed"] or match["bare"]
    number = re.sub(r"\s", "", raw)
    scale = (
        1_000_000
        if unit in {"triệu", "tr", "million", "củ"}
        else 1_000
        if unit in {"nghìn", "ngàn", "thousand", "k"}
        else 1
    )
    try:
        if scale == 1:
            if not re.fullmatch(r"\d+|\d{1,3}([.,\s])\d{3}(?:\1\d{3})*", raw):
                return None
            return Decimal(number.replace(".", "").replace(",", ""))
        return Decimal(number.replace(",", ".")) * scale
    except InvalidOperation:
        return None


Span = tuple[Decimal, Decimal]


def span(text: str, match: re.Match[str]) -> Span | None:
    """The lowest and the highest sum that the wording is right for."""
    value = amount(match)
    if value is None:
        return None
    step = Decimal(1000)  # The last figure that was given, at most a million.
    while step < 1_000_000 and value % (step * 10) == 0:
        step *= 10
    # "Khoảng 15 đến 25 triệu" rounds both.
    told = rounded.search(_and_up_to.sub("", text[: match.start()]))
    if told is None:
        short = (match["unit"] or "").lower() in {"triệu", "tr", "million"}
        # "24,4 triệu" says itself that it is rounded.
        near = step / 2 if short and step == 100_000 and value >= 10_000_000 else 0
        return value - near, value + near
    if told["around"]:
        near = max(value * 3 / 100, min(step / 2, value / 10))
        return value - near, value + near
    return (value * 7 / 10, value - 1) if told["under"] else (value, value + step - 1)


def amounts_in(text: str) -> list[int]:
    """The sums of money in a text that model_text has written in full."""
    found = (amount(match) for match in money.finditer(text))
    return [int(value) for value in found if value is not None]


@dataclass
class Rules:
    """What the shop has written down, and what the visitor has said."""

    heard: list[str] = field(default_factory=list)
    # The answers of staff, the workshop and the points, each with its title in front.
    documents: list[str] = field(default_factory=list)
    places: list[Place] = field(default_factory=list)  # Where the shop sends to.
    orders: bool = False  # Whether the visitor's own were looked up.

    def broken(self, text: str) -> Kind | None:
        """What a sentence says about the shop that is written down nowhere."""
        if _warranty.search(text) and _length_of_time.search(text):
            return "warranty"
        if (
            _promise.search(text)
            or (_settled.search(text) and not self.orders)
            or (not negated.search(text) and self._made_up(_called_back, text))
        ):
            return "promise"
        text = in_digits(text)
        if not self._contacts_hold(text):
            return "contact"
        written = " \n".join(self.documents)
        known = quantities(written)
        waiting = bool(_while_on.search(text))
        about_instalments = bool(
            _instalments.search(text) or _instalments.search("".join(self.heard[:1]))
        )
        denied = absent = False
        for clause in _with_denial(clauses.split(text)):
            goes_on = not _own_subject.search(clause)
            denied = (
                bool(_not_offered.search(clause)) or (denied and goes_on) or waiting
            )
            absent = bool(negated.search(clause)) or (absent and goes_on)
            stated = quantities(clause)
            if stated and _warranty.search(clause):
                return "warranty"
            shares = {one for one in stated if one[1] == "percent"}
            refused = shares - quantities(without_refused(clause))
            shares -= refused & quantities(" ".join(self.heard))
            if (shares - known and not _measured.search(clause)) or (
                _offer.search(clause)
                and not _not_offered.search(clause)
                and (_running_offer.search(clause) or not _offer.search(written))
            ):
                return "offer"
            if not denied and self._made_up(_gift, clause):
                return "offer"
            if not denied and topics_in(clause) and self._made_up(_haste, clause):
                return "rule"
            if text.rstrip().endswith("?"):
                continue
            if about_instalments and (
                (terms := _financing_terms.search(clause))
                and not negated.search(clause[: terms.start()])
            ):
                return "rule"
            if instalment := _instalments.search(clause):
                condition = _unless.search(clause)
                # A trailing condition can qualify an offer without denying it.
                claim = (
                    clause[: condition.start()]
                    if condition and condition.start() > instalment.end()
                    else clause
                )
                online = _online.search(claim)
                if _no_instalments.search(claim) or _instalment_denial.search(claim):
                    if not online and not self._made_up(
                        _store_instalments, "Instalments at the store"
                    ):
                        return "rule"
                elif online or (
                    not denied
                    and not _unless.match(clause.lstrip())
                    and (
                        not _store_instalments.search(clause)
                        or shares
                        or self._made_up(_store_instalments, clause)
                    )
                ):
                    return "rule"
            for service, kind in _services:
                # "Nhắn Zalo" names a way, and "đổi mới nếu lỗi" promises, too.
                silent = absent if kind == "contact" else denied
                strict = kind in {"warranty", "contact"}
                if not silent and self._made_up(service, clause, strict=strict):
                    return kind
        if not self._free_holds(text):
            return "offer"
        return None if self._deadlines_hold(text) else "rule"

    def _made_up(
        self, words: re.Pattern[str], clause: str, *, strict: bool = False
    ) -> bool:
        """Whether a clause that denies nothing offers what no document offers."""
        said = words.search(clause)
        # "If you want to pay in cash" offers nothing, "in cash if you like" does.
        if said is None or (_unless.search(clause[: said.start()]) and not strict):
            return False
        return not any(
            words.search(line)
            and not any(one.search(line) for one in (_not_offered, _unless, _while_on))
            for document in self.documents
            for line in lines_in(document)[1:]  # The title only names the subject.
        )

    def _free_holds(self, text: str) -> bool:
        """Whether what costs nothing here costs nothing in a document, too."""
        rest = _free.sub(" ", text)
        if rest == text or _not_offered.search(rest) or text.rstrip().endswith("?"):
            return True
        said = _charges_in(text) or _charges_in(" ".join(self.heard[:1]))
        for document in self.documents:
            for line in lines_in(document)[1:]:
                bare = _free.sub(" ", line)
                if bare == line or _not_offered.search(bare):
                    continue
                named = _charges_in(line)
                if named <= said if named else len(_words(bare) & _words(rest)) > 1:
                    return True
        return False

    def _contacts_hold(self, text: str) -> bool:
        """Whether an address, a number or an opening hour is written down."""
        told = [match[0] for match in _reach.finditer(without_own_site(text))]
        for match in _street.finditer(text):
            name = match["ward"] or match["street"]
            if name.isdigit() or name[0].isupper():
                told.append(match[0])
        for match in _store_at.finditer(text):
            name = match["there"] or match["here"]
            if (
                not (sending.search(match[0]) or negated.search(match[0]))
                and not any(city.search(name) for city in stores.values())
                and not any(
                    name in line and _store_word.search(line)
                    for document in self.documents
                    for line in lines_in(document)
                )
            ):
                return False
        known = _squeezed(" ".join([*self.documents, *self.heard]))
        if not all(_squeezed(one) in known for one in told):
            return False
        times = clock_times(text)
        written = " ".join(self.documents)
        if _visit.search(text) and not times <= clock_times(
            " ".join([written, *self.heard])
        ):
            return False
        if not _opening.search(text) or negated.search(text):
            return True
        return clock_times(text) <= clock_times(
            " ".join(self.documents)
        ) and not self._made_up(_open_days, text)

    def _rows(self, text: str) -> list[str]:
        """What the lists say of the services that a text names."""
        said = text.casefold()
        rows = (row for document in self.documents for row in rows_in(document))
        return [terms for name, terms in rows if name in said]

    def sent_to(self, text: str) -> list[Place]:
        """The places of a sentence on delivery, or else those of the question."""
        if not sending.search(text):
            return []
        asked = "".join(self.heard[:1])
        return destinations(text, self.places) or destinations(asked, self.places)

    def fees(self, text: str, clause: str, grams: int, *, goods: bool) -> set[int]:
        """What services and the delivery cost, where the clause can be about them."""
        sent, places = sending.search(clause), self.sent_to(text)
        known: set[int] = set()
        if not (sent and places):
            told = self._rows(clause) or self._rows(text) or self.documents
            known.update(*map(amounts_in, told))
        if sent or not goods:
            for place in places or self.places:
                least = place.fee(grams) or 0
                known |= {one for one in amounts_in(place.terms) if one >= least}
        return known

    def _one_service(self, text: str) -> bool:
        """Whether a price and a number of minutes belong to the same service."""
        sums = set(amounts_in(text))
        minutes = {one for one in quantities(text) if one[1] == "minutes"}
        priced = [
            quantities(terms)
            for document in self.documents
            for _, terms in rows_in(document)
            if sums & set(amounts_in(terms))
        ]
        return (
            not minutes
            or not any(priced)
            or any(minutes & figures for figures in priced)
        )

    def _deadlines_hold(self, text: str) -> bool:
        """Whether every deadline is written down for what the sentence is about."""
        if not self._one_service(text):
            return False
        if rows := self._rows(text):  # A service has a time of its own.
            short = {one for one in quantities(text) if one[0] < 1440}
            if {one for one in short if one[1] == "minutes"} - quantities(
                " ".join(rows)
            ):
                return False
        about, places = topics_in(text), self.sent_to(text)
        # "About 3 days" answers the question.
        if not (about or rows) and len(text.split()) <= 8:
            about = topics_in(" ".join(self.heard[:1]))
        known: set[Figure] = set()
        for document in self.documents:
            for topics, figures in rules_in(document):
                if topics & about == {"delivery"} and places:
                    continue  # The place that is named has days of its own.
                if topics & about:
                    known |= figures
        if "delivery" in about:
            days = [day for place in places or self.places for day in place.days]
            origins = [
                city
                for city in stores.values()
                if re.search(rf"{_from}(?:{city.pattern})", text, re.IGNORECASE)
            ]
            if len(origins) == 1:  # "From Hanoi" takes the days from there.
                days = [day for day in days if origins[0].search(day)]
            known |= quantities(" ".join(days))
        heard = quantities(" ".join(self.heard))
        return not about or all(
            not (strange := quantities(clause) - known)
            or (strange <= heard and bool(_not_agreed.search(clause)))
            for clause in clauses.split(text)
        )
