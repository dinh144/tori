import os
import re
import unicodedata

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
_house = r"\b\d{1,4}[a-zđ]?(?:/\d{1,4}[a-zđ]?)*"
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
    r"|ngân hàng|ngan hang|bank)\b)*"
)
_links_and_accounts = (
    # Email, also spelled out, and links, which can carry an order token.
    rf"[\w.+%-]+\s*@\s*{_pressure}[\w-]+(?:\.[a-z][\w-]*)+",
    r"[\w.+%-]*@(?!\d)[\w.-]+|https?://\S+|\bwww\.\S+",
    (
        r"(?<![\w.+-])(?!(?:look|buy|bought|see|seen|sold|sells?|shop|order|available|is|mua|xem)\b)"
        rf"[\w+-]+(?:{_dot}[\w+-]+)*\s*[(\[]?\b(?:at|a c[òo]ng)\b[)\]]?\s*"
        rf"[\w-]+(?:{_dot}[\w-]+)*?{_dot}(?:com|vn|net|org|edu|info|io|me|co|uk|test)\b"
    ),
    # A labelled identifier, also a round one that would read as an amount.
    (
        r"\b(?:stk|(?:số|so) (?:tài khoản|tai khoan|thẻ)|(?:account|card) (?:number|no\b\.?)|iban"
        r"|cccd|cmnd|căn cước(?: công dân)?|can cuoc|chứng minh(?: nhân dân| thư)?|passport"
        r"|hộ chiếu|ho chieu|mst|mã số thuế|ma so thue)\b"
        rf"{_link}(?:(?!(?:xe|mua|dưới|duoi|under|tầm|tam)\b)[^\W\d]+[\s:]+)?{_link}"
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
        r"|order (?:id|code|number|no\.?))\s*(?:là|is)?\s*[:#]?\s*(?=[\w-]*\d)[\w-]{4,}"
    ),
    r"\border\s*#\s*[\w-]+",
)
_phones_and_cards = (
    # Phones: Vietnamese numbers never start with 00, so grouped prices are safe.
    r"(?<![\w.,])(?!\+\d{1,3}(?:[.,]\d{3})+(?!\d))(?:\+|00)[1-9]\d{0,2}(?:[ .()\-/]*\d){7,12}(?!\d)",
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
    rf"{_house}\s+(?:(?:đường|phố)\s+)?{_plain_street}(?:\s+\w+){{1,3}}?(?=\s*,?\s*{_district}\b)",
    rf"\b\d{{1,4}}(?:[a-zđ]|/\d[\da-zđ/]*)\s+{_street}\s+\w+",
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
        rf"\s*,?\s*{_district}(?:\b|(?<=\d))"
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
    r"\b(?:địa chỉ|dia chi|address)\s*(?:là|is|:)?\s*(?=\d)[^\n;!?]+",
    # A name is removed only where it is announced; a bare name may pass.
    (
        r"\b(?:tên (?:tôi|mình|em|anh|chị) là|(?:tôi|mình|em|anh|chị) tên(?: là)?"
        rf"|my name is)\s+(?!gì\b|không\b|là gì)(?-i:{_capital}\w*(?:\s+{_capital}\w*){{0,4}}|\w+)"
    ),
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
                r"(?<![\w@-])(?:[\w-]+\.)+(?:[a-z]{2,}/|(?:com|vn|net|org|info|io|me|co|ly|link"
                r"|xyz|shop|store|site|online|top|app|page|dev|vip|club|cc|gg|ru|cn|tk)\b)"
            ),
        )
    ),
    re.IGNORECASE,
)
# What leads to one person: the ways to reach them, their accounts and their orders.
_personal = re.compile(
    "|".join(_links_and_accounts + _order_codes + _phones_and_cards), re.IGNORECASE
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


def shows_contact(sentence: str) -> bool:
    """A phone or account number, an email, or a link that leaves this site."""
    text = _visible(sentence).translate(str.maketrans("", "", "*`~"))
    return bool(_contact.search(without_own_site(text)))


def personal_details(text: str) -> list[str]:
    return [found[0] for found in _personal.finditer(_visible(text))]


def model_text(message: str) -> str:
    """Remove private data by pattern and write shop shorthand as clear values."""
    message = _visible(message)
    message = clear_amounts(_private.sub("[private]", message))
    return _metres.sub(
        lambda found: f"{found[1]}{(found[2] or found[3]).ljust(2, '0')} cm", message
    ).strip()
