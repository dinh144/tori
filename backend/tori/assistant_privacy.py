import os
import re
import unicodedata

from tori.accents import fold

# House number followed by the usual first words of Vietnamese street names. A plain
# "number + words" rule would also remove "54 Trek Domane" or "2 mũ bảo hiểm".
_street = (
    r"(?:nguyễn|nguyen|trần|tran|lê|le|phạm|pham|hoàng|hoang|huỳnh|huynh|phan|vũ|vu|võ|vo"
    r"|đặng|dang|bùi|bui|đỗ|do|hồ(?! chí minh)|ngô|ngo|dương|duong|lý|ly|đinh|dinh|tôn|ton"
    r"|trương|truong|hai bà|hai ba|bà triệu|điện biên|dien bien|cách mạng|cach mang"
    r"|quang trung|pasteur|xô viết|nam kỳ|kim mã|cầu giấy|tây sơn|thái hà|láng|lạc long)"
)
# Typed without capitals, only names that are not also ordinary words (võ, lý, do, phan).
_plain_street = r"(?:nguyễn|nguyen|trần|lê|phạm|pham|hoàng|hoang|huỳnh|huynh|bùi|điện biên|cách mạng|hai bà)"
# No pattern may have two open-ended parts side by side that take the same signs: one long
# run of them would take the square of its length. "++" and "*+" give nothing back.
_house = r"\b\d{1,4}[a-zđ]?(?:/\d{1,4}[a-zđ]?){0,9}"
_district = r"(?:quận|quan|phường|phuong|huyện|xã|thành phố|tp|[qp]\.?\s*\d)"
_capital = "[A-ZÀÁÂÃÈÉÊÌÍÒÓÔÕÙÚÝĂĐĨŨƠƯẠ-Ỹ]"
_not_a_street = (
    r"(?!(?:trek|giant|canyon|specialized|liv|brompton|bontrager|shimano|sram|maxxis|fizik"
    r"|bell|control|mini|size)\b)"
)
_dot = r"(?:\.|\s+(?:dot|ch[ấa]m)\s+|\s*[(\[]\s*(?:dot|ch[ấa]m|\.)\s*[)\]]\s*)"
_pressure = r"(?!\d+(?:[.,]\d+)?\s*(?:psi|bar)\b)"
# What may stand between a label and its number: "stk của mình là", "account number is".
_link = (
    r"(?:[\s:#.-]|\b(?:của|cua|mình|minh|tôi|toi|em|anh|chị|là|la|số|so|is|my|no|number"
    r"|ngân hàng|ngan hang|bank)\b)*+"
)
# Before the "@". Inside a run of such signs, as after another match, 64 are enough.
_mailbox = r"(?:(?<![\w.+%-])[\w.+%-]++|[\w.+%-]{1,64}+)"
_links_and_accounts = (
    # Email, also spelled out, and links, which can carry an order token.
    rf"{_mailbox}\s*@\s*{_pressure}[\w-]+(?:\.[a-z][\w-]*)+",
    rf"{_mailbox}?@(?!\d)[\w.-]+|https?://\S+|\bwww\.\S+",
    (
        r"(?<![\w.+-])(?!(?:look|buy|bought|see|seen|sold|sells?|shop|order|available|is|mua|xem)\b)"
        rf"[\w+-]+(?:{_dot}[\w+-]+){{0,9}}\s*[(\[]?\b(?:at|a c[òo]ng)\b[)\]]?\s*"
        rf"[\w-]+(?:{_dot}[\w-]+)*?{_dot}(?:com|vn|net|org|edu|info|io|me|co|uk|test)\b"
    ),
    # A labelled identifier, also a round one that would read as an amount.
    (
        r"\b(?:stk|(?:số|so) (?:tài khoản|tai khoan|thẻ)|(?:account|card) (?:number|no\b\.?)|iban"
        r"|cccd|cmnd|căn cước(?: công dân)?|can cuoc|chứng minh(?: nhân dân| thư)?|passport"
        r"|hộ chiếu|ho chieu|mst|mã số thuế|ma so thue)\b"
        rf"{_link}(?:(?!(?:xe|mua|dưới|duoi|under|tầm|tam)\b)[^\W\d]+[\s:]{_link})?"
        r"[a-z]{0,3}\d(?:[ .-]?\d){5,18}(?!\d)"
    ),
    (
        rf"\b(?:tài khoản|tai khoan|thẻ|account|card)\b{_link}(?![\d -]*000000\b)"
        r"\d(?:[ -]?\d){7,18}(?![.,]?\d|\s*(?:đ|₫|vnd|vnđ|đồng))"
    ),
)
_order_codes = (
    # Order codes: the shop's UUID or its start, TR-1001, and a labelled code.
    r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b",
    r"\b(?=[a-f]*\d)(?=\d*[a-f])[0-9a-f]{8,}\b",
    r"\b(?:tr|dh|đh|order)[-#]\d{3,}[\w-]*",
    (
        r"\b(?:mã(?: số)? đơn(?: hàng)?|ma don(?: hang)?|đơn(?: hàng)? (?:số|mã)"
        r"|order (?:id|code|number|no\.?))\s*+(?:(?:là|is)\s*+)?(?:[:#]\s*+)?(?=[\w-]*\d)[\w-]{4,}"
    ),
    r"\border\s*#\s*[\w-]+",
)
_phones_and_cards = (
    # Phones: Vietnamese numbers never start with 00, so grouped prices are safe.
    r"(?<![\w.,])(?!\+\d{1,3}(?:[.,]\d{3})+(?![.,]?\d))(?:\+|00)[1-9]\d{0,2}(?:[ .()\-/]*\d){7,12}(?!\d)",
    r"\(\d{3}\)\s*\d{3}[ .-]\d{4}\b",
    # The 0 of "Sirrus X 2.0 (24.439.032 ₫)" starts no phone number.
    r"(?<!\w)(?<!\d[.,])(?:\(?\+?84\)?|\(?0(?=[ ._()\-/,]*[1-9]))(?:[ ._()\-/,]*\d){8,10}(?!\d)",
    (
        r"\b(?:(?:không|một|hai|ba|bốn|tư|năm|sáu|bảy|tám|chín)[\s,.-]+){7,}"
        r"(?:không|một|hai|ba|bốn|tư|năm|sáu|bảy|tám|chín)\b"
    ),
    # Cards, identity, passport and account numbers. Round amounts are kept.
    r"\b\d{4}(?:[ .-]\d{4}){3}\b|\b0\d{3}(?:[ .-]\d{4}){2}\b",
    r"\b\d{12,}\b|\b0\d{7,}\b|\b[a-z]\d{7,8}\b",
    r"\b(?!\d*000\b)\d{8,}\b(?!\s*(?:đ|₫|vnd|vnđ|đồng))",
    r"(?<![\d.,])\d{3}([ .-])\d{3}\1(?!000\b)\d{3,4}\b(?![.,]?\d|\s*(?:đ|₫|vnd|vnđ|đồng))",
)
_addresses_and_names = (
    # Addresses.
    (
        rf"\b(?:số nhà|so nha|hẻm|ngõ|ngách|kiệt)\s*{_house[2:]}(?:\s+(?:đường|phố)\b)?"
        rf"(?-i:(?:\s+{_capital}\w*)*)"
    ),
    (
        rf"{_house}\s+(?:(?:đường|phố|street)\s+)?(?-i:(?={_capital})){_street}"
        rf"(?-i:(?:\s+{_capital}\w*)+)"
    ),
    rf"{_house}\s+(?:(?:đường|phố)\s+)?{_plain_street}(?:\s+\w+){{1,3}}?(?=(?:\s*,)?\s*+{_district}\b)",
    rf"\b\d{{1,4}}(?:[a-zđ]|/\d[\da-zđ/]{{0,40}})\s+{_street}\s+\w+",
    rf"{_house}\s+(?:nguyễn|trần|lê|huỳnh)\s+\w+",
    rf"\bsố\s+{_house[2:]}\s+(?:đường|phố)\s+(?!trường|đua|phố|sỏi|dài|đèo|núi)\w+",
    rf"{_house}\s+(?:đường|phố)(?-i:(?:\s+{_capital}\w*)+)",
    (
        rf"\b\d{{1,5}}[a-z]?\s+(?-i:(?:(?i:{_not_a_street})[A-Z][\w']*\s+){{1,3}}"
        r"(?:St|Rd|Ave|Blvd|Dr|Ln|Ct|Road|Drive|Way|Court|Place)\b)"
        r"(?!\s+(?:bikes?|bicycles?|tyres?|tires?|helmets?|wheels?|shoes|pedals?))"
    ),
    (
        rf"{_house}(?-i:(?:\s+(?i:{_not_a_street}){_capital}\w*){{2,5}})"
        rf"(?:\s*,)?\s*+{_district}(?:\b|(?<=\d))"
    ),
    (
        r"\b\d{1,5}[a-z]?\s+(?!inch|speed|mm|cm|kg|km|million)(?:[a-z']+\s+){1,2}"
        r"(?:street|avenue|lane|boulevard|ave|blvd|st|rd)\b(?!\s+(?:bikes?|bicycles?|tyres?|tires?))"
    ),
    (
        r"\b(?:(?:địa chỉ|dia chi)(?:\s+(?:của|cua|tôi|toi|mình|minh|em|nhà|nha|giao|nhận|hàng))+"
        r"\s*(?:là|la|ở|o|:)|(?:my|home|shipping|delivery) address(?:\s+is|:))"
        r"(?!\s*(?:đâu|dau|gì|gi)\b)[^\n;!?]+"
    ),
    r"\b(?:địa chỉ|dia chi|address)\s*+(?:(?:là|is|:)\s*+)?(?=\d)[^\n;!?]+",
    # A name is removed only where it is announced; a bare name may pass.
    (
        r"\b(?:tên (?:tôi|mình|em|anh|chị) là|(?:tôi|mình|em|anh|chị) tên(?: là)?"
        rf"|my name is)\s+(?!gì\b|không\b|là gì)(?-i:{_capital}\w*(?:\s+{_capital}\w*){{0,4}}|\w+)"
    ),
)
# A Vietnamese number that goes on after a line end, as in two short messages. Its length
# is exact, so that "2 cái" on the next line stays, and so does an amount in millions.
_gap = r"(?:[ .()\-\t\r]|\n(?![ \t]*\d{1,3}(?:[.,]\d{3}){2}(?!\d)))*+"
_split_phone = re.compile(
    rf"(?<!\w)(?<!\d[.,])(?:\(?\+?84\)?(?:{_gap}0)?|\(?0){_gap}"
    rf"(?:[35789](?:{_gap}\d){{8}}|2(?:{_gap}\d){{9}})(?!\d)"
)


def _typed(names: str) -> str:
    """Each word with its own accents or with none: "nguyên" and "phần" are no names."""
    return "|".join(
        r"\s+".join(
            word if word == fold(word) else f"(?:{word}|{fold(word)})"
            for word in name.split()
        )
        for name in names.split(", ")
    )


# Streets of the big cities that are no ordinary words, "ba trieu" (money) left out.
_known_street = _typed(
    "lê lợi, lê lai, lê duẩn, lê thánh tôn, lê văn sỹ, lê văn lương, lê văn việt"
    ", lê hồng phong, lê quang định, lê đại hành, lý thường kiệt, lý thái tổ, lý tự trọng"
    ", lý chính thắng, lý nam đế, tôn đức thắng, trần hưng đạo, trần phú, trần quang khải"
    ", trần nhân tông, trần duy hưng, trần quốc toản, trần thái tông, trần não"
    ", phan chu trinh, phan châu trinh, phan đình phùng, phan xích long, phan văn trị"
    ", phan đăng lưu, phan bội châu, võ văn tần, võ văn kiệt, võ văn ngân, võ thị sáu"
    ", võ nguyên giáp, võ chí công, bùi viện, bùi thị xuân, hoàng diệu, hoàng hoa thám"
    ", hoàng văn thụ, hoàng quốc việt, hoàng sa, trường chinh, trương định, trường sa"
    ", phạm ngũ lão, phạm văn đồng, phạm ngọc thạch, phạm hùng, phạm văn chiêu"
    ", đinh tiên hoàng, đinh bộ lĩnh, ngô quyền, ngô tất tố, ngô gia tự, hai bà trưng"
    ", điện biên phủ, cách mạng tháng tám, cách mạng tháng 8, đồng khởi, cống quỳnh"
    ", quang trung, kim mã, cầu giấy, xuân thủy, xuân thuỷ, giải phóng, thái hà, láng hạ"
    ", xã đàn, khâm thiên, tô hiến thành, sư vạn hạnh, pasteur"
    ", nguyễn trãi, nguyễn huệ, nguyễn du, nguyễn thị minh khai, nguyễn đình chiểu"
    ", nguyễn văn cừ, nguyễn văn linh, nguyễn văn trỗi, nguyễn văn đậu, nguyễn văn lượng"
    ", nguyễn văn quá, nguyễn văn nghi, nguyễn hữu cảnh, nguyễn hữu thọ, nguyễn công trứ"
    ", nguyễn tri phương, nguyễn chí thanh, nguyễn bỉnh khiêm, nguyễn thái học"
    ", nguyễn thái bình, nguyễn thái sơn, nguyễn kiệm, nguyễn oanh, nguyễn thượng hiền"
    ", nguyễn khuyến, nguyễn trung trực, nguyễn an ninh, nguyễn cư trinh"
    ", nguyễn duy trinh, nguyễn tất thành, nguyễn thiện thuật, nguyễn khánh toàn"
    ", nguyễn lương bằng, nguyễn trường tộ, nguyễn phong sắc, nguyễn hoàng tôn"
    ", nguyễn ảnh thủ, nguyễn thần hiến, nguyễn cảnh chân, nguyễn trọng tuyển"
    ", nguyễn thị thập, nguyễn thị định, nguyễn xiển, nguyễn khang, nguyễn sơn hà"
    ", nguyễn hồng đào, nguyễn quý đức, nguyễn ngọc vũ, nguyễn khắc nhu"
    ", huỳnh thúc kháng, huỳnh tấn phát, huỳnh văn bánh, huỳnh mẫn đạt"
)
_middle_name = r"(?:văn|thị|đình|hữu|công|trọng|ngọc|chí|tri|đức|xuân)"
# Bare "do", "ho", "dang", "vo" and "nguyen" are ordinary words far more often than names.
_family = _typed("lê, lý, trần, phạm, hoàng, phan, vũ, bùi, ngô, đinh")
_no_name = _typed(
    "xe, đồ, ở, tại, cho, còn, có, con, đến, và, về, gần, bạn, bản, tới, quà, qua, chiếc, bộ"
    ", cái, hộp, kiện, giá, liệu, tem, khung, tắc, nhân, vỏ, khối, zin, xi, cặp, sơn, seal"
    ", màu, size, giao, mua"
)
_road = r"(?:(?:đường|duong|phố|pho)\s+)"
# Not the last part of a phone number with a name after it.
_number_of_house = (
    r"(?<![\w.,/-])(?<!\d\s)\d{1,4}[a-zđ]?(?:/\d{1,4}[a-zđ]?)*+(?:\s*,)?\s++"
)
# Addresses typed in any case, with or without accents.
_typed_address = re.compile(
    rf"{_number_of_house}(?:"
    # "2 tay son den" is a pair of handlebars, painted black.
    rf"{_road}?(?:{_known_street}|tây\s+sơn|{_typed('tôn thất')}\s+\w+"
    rf"|(?:nguyễn|huỳnh)\s+{_middle_name}\s+\w+)\b"
    # Any other street named after a person, when a district or city follows.
    rf"|{_road}?(?:{_family}|{_typed('nguyễn, huỳnh')})"
    rf"(?:\s+(?!(?:{_no_name})\b)[^\W\d_]+){{1,3}}(?=(?:\s*,)?\s*+"
    r"(?:(?:quận|quan) (?:\d|(?!t[âa]m\b|tr[ọo]ng\b)[^\W\d_])|q\.?\s?\d|phường|phuong"
    rf"|huyện|huyen|tp|{_typed('thành phố, hà nội, hồ chí minh, sài gòn')}|hcm)"
    r"|\s*,\s*[pq]\b)"
    rf"|{_road}(?:{_family}|đỗ|hồ|đặng|võ)\s+\w+)"
    # "700 đường số 2" is a road bike.
    rf"|(?!(?:700|650)\b){_number_of_house}{_road}(?:số|so)\s+\d+"
    rf"|\b(?:{_typed('hẻm, ngách, ngõ, kiệt')})\s*\d{{1,4}}[a-zđ]?(?:/\d{{1,4}}[a-zđ]?)++"
    rf"(?:(?:\s*,)?\s+{_road}?(?:{_known_street})\b)?",
    re.IGNORECASE,
)
_private = re.compile(
    "|".join(
        _links_and_accounts + _order_codes + _phones_and_cards + _addresses_and_names
    ),
    re.IGNORECASE,
)
# What an answer may never show: the shop's own addresses and codes are not in this.
_contact = re.compile(
    "|".join(
        (
            *_links_and_accounts,
            *_phones_and_cards,
            # A link written without a scheme.
            (
                r"(?<![\w@-])(?:[\w-]+\.){1,9}(?:[a-z]{2,}/|(?:com|vn|net|org|info|io|me|co|ly|link"
                r"|xyz|shop|store|site|online|top|app|page|dev|vip|club|cc|gg|ru|cn|tk)\b)"
            ),
        )
    ),
    re.IGNORECASE,
)

_figure = r"\d{1,4}(?:[.,]\d{1,2})?"
_million = r"(?:triệu|trieu|tr|củ(?!\s*(?:sạc|đề)))"
_currency = r"(?:\s*(?:đồng|vnđ|vnd|đ|₫)(?!\w))?"
_range = re.compile(
    rf"(?<![\w.,])({_figure})\s*(?:-|–|—|đến|den|tới|toi|to)\s*({_figure})\s*{_million}\b{_currency}",
    re.IGNORECASE,
)
_millions = re.compile(
    rf"(?<![\w.,])({_figure})\s*(?:{_million}(?:(\d{{1,3}})\b|\s*(rưỡi|ruoi)\b)"
    rf"|triệu\s+(\d)(?=\s*(?:$|[,.;?!]|đổ|trở|thôi|đồng|vnd))|(?:tr|trieu|củ(?!\s*(?:sạc|đề)))\b)"
    rf"{_currency}",
    re.IGNORECASE,
)
_plain = re.compile(
    rf"(?<![\w.,-])(\d{{3,8}}000)\b(?!\s*(?:km|m|mah|wh|w|lumens?|lux|g|gram|vòng|bước)\b){_currency}",
    re.IGNORECASE,
)
# "1m73", "1.73m" and "1,7 m".
_metres = re.compile(
    r"(?<![\w.,])([12])(?:m\s?(\d{1,2})|[.,](\d{1,2})\s?m)(?!\w|[.,]\d)", re.IGNORECASE
)


def _vnd(amount: float) -> str:
    return f"{round(amount):,}".replace(",", ".") + " VND"


def _number(value: str) -> float:
    return float(value.replace(",", ".")) * 1_000_000


def _single(match: re.Match[str]) -> str:
    whole, joined, half, spaced = match.groups()
    part = joined or spaced
    return _vnd(
        _number(whole) + (500_000 if half else float(f"0.{part or 0}") * 1_000_000)
    )


def clear_amounts(message: str) -> str:
    """Write shop shorthand (15tr, 1tr5, 10-15 triệu, 15000000) as full VND amounts."""
    message = _range.sub(
        lambda found: f"{_vnd(_number(found[1]))} - {_vnd(_number(found[2]))}", message
    )
    message = _millions.sub(_single, message)
    return _plain.sub(lambda found: _vnd(int(found[1])), message)


def _visible(text: str) -> str:
    """Undo look-alike characters and drop invisible ones, so patterns see the text."""
    return "".join(
        char
        for char in unicodedata.normalize("NFKC", text)
        if char.isspace() or unicodedata.category(char) not in {"Cc", "Cf"}
    )


def without_own_site(text: str) -> str:
    """The text without this site's own name, so that only links that leave it stand out."""
    origin = os.environ.get("APP_ORIGIN", "http://localhost:5173").rstrip("/")
    host = re.escape(origin.split("://")[-1])
    # Only the site's own name is taken out: its path is still checked with the rest.
    own = rf"(?<![\w.@-])(?:https?://)?{host}(?=/(?!/)|[.,!?;:)\]'\"]*(?:\s|$))"
    return re.sub(own, " ", text, flags=re.IGNORECASE)


def holds_private(text: str) -> bool:
    """Something that `model_text` would remove."""
    return bool(_private.search(_visible(text)))


def shows_contact(sentence: str) -> bool:
    """A phone or account number, an email, or a link that leaves this site."""
    text = _visible(sentence).translate(str.maketrans("", "", "*`~"))
    return bool(_contact.search(without_own_site(text)))


def _without_private(text: str) -> str:
    """All patterns read the same text and what they find is joined: one after the other,
    the first would take a part and the next no longer know the rest."""
    spans = sorted(
        match.span()
        for pattern in (_private, _split_phone, _typed_address)
        for match in pattern.finditer(text)
    )
    parts: list[str] = []
    end = 0
    for start, stop in spans:
        if start > end or not parts:
            parts += text[end:start], "[private]"
        end = max(end, stop)
    return "".join(parts) + text[end:]


def model_text(message: str) -> str:
    """Remove private data by pattern and write shop shorthand as clear values."""
    message = clear_amounts(_without_private(_visible(message)))
    return _metres.sub(
        lambda found: f"{found[1]}{(found[2] or found[3]).ljust(2, '0')} cm", message
    ).strip()
