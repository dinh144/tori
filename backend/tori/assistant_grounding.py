"""Check what an answer says about price, stock and size against this turn's records.

The product cards carry the real data, so the check is strict: a statement that cannot be
tied to one product and to its record is replaced, also when it happens to be true.
shortcut: one unknown word that opens a sentence is seen as a product only right before
"giá" or "costs", add a brand list if the live run shows other forms.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
from itertools import pairwise, product
from typing import Literal

from pydantic import JsonValue

from tori.assistant_privacy import clear_amounts
from tori.assistant_tools import MOST_VARIANTS, by_ear, plain

# What an unbacked sentence was about. The turn record keeps this and never the text.
Kind = Literal["price", "stock", "size", "offer", "warranty", "product", "length"]

_number = r"\d+(?:[.,]\d+|[\u00a0\u202f ]\d{3}(?!\d))*"
_currencies = r"triệu|million|nghìn|ngàn|thousand|củ|tr\b|k\b|₫|đ\b|đồng|vnd\b|usd\b|dollars?\b|\$|€|£"
_amount = re.compile(
    rf"(?P<before>vnd\b|usd\b|₫|\$|€|£)\s*(?P<prefixed>{_number})|(?P<number>{_number})\s*(?P<unit>{_currencies})"
    r"|(?P<bare>(?<![\w.,-])(?:\d{1,3}(?:[.,]\d{3})+|\d{6,})(?![\w-]|[.,]\d|\s*(?:mah|wh|km|m|g|lumens?|lux|vòng)\b))",
    re.IGNORECASE,
)
_spelled = (
    r"một|mốt|hai|ba|bốn|tư|năm|lăm|sáu|bảy|tám|chín|mười|mươi|trăm|rưỡi"
    r"|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\w+teen"
    r"|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|half"
)
_ungrounded_amount = re.compile(
    r"\b(?:giá|price|costs?|priced|giảm|discount)\s*(?:là|is|at|of|:|còn|chỉ|only|khoảng|about|tầm)*\s*\d+"
    r"(?![\d.,]*\s*(?:xe|mẫu|chiếc|sản phẩm|loại|bikes?|models?|products?)\b"
    r"|[\d.,]*\s*(?:%|phần trăm|percent))"
    rf"|\b(?:{_spelled})\s+(?:triệu|nghìn|ngàn|đồng|củ|million|thousand|dollars?|dong)\b",
    re.IGNORECASE,
)
_limit = re.compile(
    r"(?P<under>dưới|không quá|tối đa|đến|tới|(?:rẻ|thấp|ít|không) hơn|vnd\s*-|under|below|up to|within|less than|at most)"
    r"|(?P<over>trên|hơn|từ|vượt|over|above|more than|at least|exceeds?)"
    r"|(?P<budget>ngân sách|budget)",
    re.IGNORECASE,
)
# "trong tầm 60 triệu": the visitor's money again. "Giá trong khoảng" would be a price.
_within = re.compile(
    r"(?<!giá )(?<!price )(?<!priced )\b(?:trong|within|in)\s+"
    r"(?:(?:tầm|khoảng|mức|phạm vi|ngân sách|giá|the|a|range|budget|of|about|around)\s+)*$",
    re.IGNORECASE,
)
_range_goes_on = re.compile(
    rf"\s*(?:-|–|—|đến|tới|to|and|và)\s*(?={_number})", re.IGNORECASE
)
_outside = re.compile(
    r"\b(?:(?:không|chưa|not) (?:nằm|thuộc|trong|phù hợp|within|in|under)|ngoài|outside)\b",
    re.IGNORECASE,
)
# "I cannot confirm 1.000đ" repeats what the visitor asked for and promises nothing.
_refused = re.compile(
    r"\b(?:không|chưa)(?:(?: (?:thể|có quyền|được phép|được))*"
    r" (?:xác nhận|áp dụng|đồng ý|chấp nhận|duyệt)"
    r"|(?: (?:thể|có quyền|được phép|được))+ (?:bán|giảm|hạ))\b"
    r"|\b(?:cannot|can['’]t|can not|unable to|not able to|won['’]t)\s+(?:\w+\s+)?"
    r"(?:confirm|apply|accept|approve|sell|honou?r|offer|give)\b",
    re.IGNORECASE,
)
_further = re.compile(r"\b(?:quá|thêm|further|extra|chỉ|only)\b", re.IGNORECASE)
_cheaper = r"(?:rẻ|thấp|ít) hơn|kém|cheaper|less|lower|saves?"
_dearer = r"(?:đắt|cao|mắc|nhiều) hơn|dearer|pricier|higher|more"
_difference = re.compile(
    rf"\b(?:(?P<cheaper>{_cheaper})|(?P<dearer>{_dearer})"
    r"|chênh lệch|chênh|cách nhau|hơn nhau|difference|gap|apart)\b",
    re.IGNORECASE,
)
_total = re.compile(
    r"\b(?:tổng|cộng|cả hai|cả 2|total|together|both|combined|sum)\b", re.IGNORECASE
)
_price_word = re.compile(
    r"\b(?:giá|price|priced|costs?)\s*(?:(?:là|từ|chỉ|còn|is|at|from|only)\s*)*$",
    re.IGNORECASE,
)
_nothing_found = re.compile(
    r"\b(?:không có|chưa có|không còn|không tìm thấy|chưa tìm thấy|no(?! (?:problem|worries|doubt))|none|nothing"
    r"|don't have|do not have|(?:couldn't|could not|didn't|did not) find)\b",
    re.IGNORECASE,
)
_reduction = re.compile(
    r"\b(?:giảm|khuyến mãi|tặng|hoàn|discount|off|refund|voucher|sale)\b", re.IGNORECASE
)

# "Với 16 triệu, ..." opens with the visitor's money and goes on to something else.
_money_first = re.compile(
    r"\s*(?:(?:với|trong|tầm|khoảng|mức|with|for|around|about)\s+)+", re.IGNORECASE
)
_goes_on = re.compile(
    r"\s*(?:,|thì\b|bạn\b|mình\b|you\b)(?!\s*(?:giá|là|price)\b)\s*\w", re.IGNORECASE
)
_offer = re.compile(
    r"\b(?:khuyến mãi|khuyến mại|ưu đãi|giảm giá|đang giảm|giảm \d|sale|discount\w*|promotions?|promo|vouchers?)\b",
    re.IGNORECASE,
)
_percent = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:%|phần trăm\b|percent\b)", re.IGNORECASE)
_measured = re.compile(
    r"\b(?:pin|sạc|battery|charg\w*|carbon|cotton|polyester|nylon|tái chế|recycled|dốc|grade|gradient)\b",
    re.IGNORECASE,
)
_not_offered = re.compile(
    r"\b(?:không(?! chỉ)|chưa|hỏi|liên hệ|no|not(?! only)|cannot|ask|contact)\b|n['’]t\b",
    re.IGNORECASE,
)
# "If you have seen an offer, ask staff" promises none.
_if_seen = re.compile(
    r"\b(?:nếu|if)\s+(?:bạn|you)\s+(?:đang\s+|đã\s+)?(?:thấy|có|see|have|saw|got)\b",
    re.IGNORECASE,
)
_ask_staff = re.compile(r"\b(?:hỏi|liên hệ|ask|contact)\b", re.IGNORECASE)
# No record of the shop holds a warranty, so a stated length has nothing behind it.
_warranty = re.compile(r"\b(?:bảo hành|warrant\w+|guarantee\w*)\b", re.IGNORECASE)
_length_of_time = re.compile(
    rf"\b(?:(?:\d+|{_spelled})[\s-]*(?:năm|tháng|years?|months?)|trọn đời|lifetime)\b",
    re.IGNORECASE,
)
_joined = re.compile(r"(?:\s|,|/|&|\b(?:và|với|hoặc|hay|cùng|and|or|with)\b)*")
_other = re.compile(r"\b(?:kia|còn lại|other)\b", re.IGNORECASE)
_compared = re.compile(r"\b(?:hơn|than)\b", re.IGNORECASE)
_letters = r"XXXL|3XL|XXS|2XS|XS|XXL|2XL|XL|M/L|ML|S|M|L"
_size = re.compile(
    rf"(?<![\w/'’.-])(?<!\d )(?:(?-i:{_letters})|(?<=size )(?:{_letters})|(?<=cỡ )(?:{_letters}))(?![\w/'’-])"
    r"|(?<![\w-])(?-i:Small|Medium|Large|SMALL|MEDIUM|LARGE)(?![\w-])"
    # "a small apartment" is no size: in small letters the next word has to fit one.
    r"|(?:(?<=size )|(?<![\w-]))(?:small|medium|large)(?=\s*(?:$|[^\w\s-])|\s+(?:sizes?|frames?|ones?|bikes?"
    r"|helmets?|models?|versions?|is|are|was|and|or|to|in|has|have|for|at|on|with|fits?|suits?|would|should|will"
    r"|can|costs?|comes?|left|units?|also|but|still|currently|now|only|available|out|sold)\b)",
    re.IGNORECASE,
)
_numbered_size = re.compile(
    r"\b(?:sizes?|cỡ|khung|frames?)\s*(?:là|is|are|:|số)?\s*"
    r"(?P<list>\d{2}(?:\.\d)?(?:\s*(?:/|-|và|hoặc|hay|đến|or|and|to)\s*\d{2}(?:\.\d)?)*)"
    r"(?![\w.,]*\d|\w|\s*(?:inch|cm|mm|[\"”x×]))",
    re.IGNORECASE,
)
_words = {"SMALL": "S", "MEDIUM": "M", "LARGE": "L"}
_list_comma = re.compile(rf"(?<=[\w\"])\s*,\s*(?=(?:{_letters}|\d{{2}})\b(?![.,]?\d))")
_clause = re.compile(r"[;:(]|,(?!\d)|\b(?:nhưng|but)\b", re.IGNORECASE)
_recommended = re.compile(
    r"\b(?:cao(?! nhất)|tall|height|hợp|vừa|nên|gợi ý|thử|fits?|suits?|suggests?|try|recommend\w*|should)\b",
    re.IGNORECASE,
)
_condition = re.compile(
    r"\b(?:nếu|kiểm tra|if|whether)\b|\bcòn (?:hàng )?(?:không|ko|hay)\b",
    re.IGNORECASE,
)
_sold_out = re.compile(
    r"\b(?:hết(?! hạn)|không còn|chưa có hàng|không có hàng|không (?:có )?sẵn|out of stock|sold out|unavailable"
    r"|(?:not|isn't|aren't) (?:currently )?(?:available|in stock)|no longer|none left)\b",
    re.IGNORECASE,
)
_in_stock = re.compile(
    r"\b(?:còn hàng|còn đủ|còn (?:size|cỡ|màu)|có sẵn|sẵn hàng|có hàng|in stock|available)\b",
    re.IGNORECASE,
)
# The link to the staff chat, and other products that the visitor may ask about.
_link_ready = re.compile(
    r"\b(?:link|chat)\s+(?:(?:is|are)\s+)?(?:(?:now|also)\s+)?available\b",
    re.IGNORECASE,
)
_ask_others = re.compile(
    r"\b(?:hỏi|ask)\b[^,.;]*\b(?:khác|other|another)\b", re.IGNORECASE
)
# "No electric bike ..." is about a group, not about the product of the page.
_none_of_a_group = re.compile(
    r"\b(?:không|chưa) (?:có|còn|tìm thấy)\b[^,.;:]*\bnào\b"
    r"|\b(?:no|any)\s+(?:[\w-]+\s+){0,3}(?:bikes?|helmets?|models?|products?|items?)\b",
    re.IGNORECASE,
)
_absent = re.compile(
    r"\b(?:không|chưa|hết|no|not|without|out of|sold out)\b|n't\b", re.IGNORECASE
)
_weight = re.compile(r"\b(?:trọng lượng|cân nặng|weights?)\b", re.IGNORECASE)
_kilograms = re.compile(r"(?<![\w.,])(\d{1,3}(?:[.,]\d+)?)\s*kg\b", re.IGNORECASE)
_carried = re.compile(
    r"\b(?:người|bạn|bé|rider|you|child|tải|chịu|load|carr\w+|up to)\b[^,;]*$",
    re.IGNORECASE,
)
_heights = re.compile(
    r"(?<!\d)(\d{3})\s*(?:cm)?\s*(?:-|–|—|đến|tới|to)\s*(\d{3})\s*cm\b", re.IGNORECASE
)
# A row of the chart, "for heights of 190–200 cm", is no advice to this rider.
_row_of_chart = re.compile(
    rf"\b(?:(?:chiều|người) cao|heights?(?: of)?)\s+{_heights.pattern}", re.IGNORECASE
)
_suits_you = re.compile(
    r"\b(?:hợp|vừa|fits?|suits?)\b[^.]*\b(?:bạn|you)\b", re.IGNORECASE
)
_colour = r"màu|colou?rs?"
_each = re.compile(
    rf"\b(?:(?:mỗi|từng)\s+(?=(?:{_colour}|size|cỡ|phiên bản)\b)|(?:each|every|per)\b\s*)"
    rf"(?:(?:{_letters})\s+)?(?:(?P<colour>{_colour})|(?P<size>sizes?|cỡ))?\b"
    rf"(?P<both>\s*(?:và|and|/|x)\s*(?:mỗi\s+)?(?:{_colour}|size|cỡ)\b)?",
    re.IGNORECASE,
)
_stores = {
    "hanoi": re.compile(r"\b(?:hà nội|ha noi|hanoi)\b", re.IGNORECASE),
    "hcmc": re.compile(
        r"\b(?:hồ chí minh|ho chi minh|hcmc?|sài gòn|sai gon|saigon)\b", re.IGNORECASE
    ),
}
_counts = dict(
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
_piece = r"(?:chiếc|cái|đôi|bộ|sản phẩm|units?|pieces?|pairs?|left|in stock|available)"
_any_store = "|".join(words.pattern for words in _stores.values())
# In words only right after "còn" or "only": "một chiếc xe" is no count.
_count = re.compile(
    rf"(?<![\w.,/#-])(?<!kèm )(?<!with )(?P<value>\d{{1,4}})(?:\s*(?:xe|bikes?))?\s*{_piece}\b"
    rf"|\b(?:còn(?: lại)?|only|just)\s+(?:(?:mỗi|chỉ|đúng|có)\s+)*(?P<spelled>{'|'.join(_counts)})\s+(?:chiếc|cái|đôi|units?|pieces?|pairs?|left|in stock)\b"
    rf"|(?<![\w.,/#-])(?P<at>\d{{1,4}})\s+(?:ở|tại|in|at)\s+(?:(?:cửa hàng|kho|tp\.?)\s*)?(?:{_any_store})"
    r"|\b(?:còn(?: lại)?|tồn(?: kho)?|only|stock)\s*(?:là|is|:|có|đúng|khoảng|about|just)*\s*(?P<left>\d{1,4})"
    r"(?![\w%\"”]|[.,]\d|\s*(?:mẫu|màu|loại|cỡ|size|phiên|cửa|lựa|models?|colou?rs?|options?|stores?"
    r"|kg|g|mm|cm|km|giờ|phút|ngày|tiếng|năm|tháng|hours?|days?|years?|months?|psi|bar|tốc)\b)",
    re.IGNORECASE,
)
_stock_words = re.compile(
    r"\b(?:còn|tồn|kho|sẵn|stock|left|available)\b", re.IGNORECASE
)
# Words that many product names share: alone they do not name a product.
_generic = {
    "disc",
    "mips",
    "line",
    "road",
    "gloves",
    "jersey",
    "sleeve",
    "speed",
    "light",
    "race",
    "path",
    "short",
    "long",
    "control",
    "tower",
    "comfort",
    "electric",
    "tool",
    "chain",
    "pedals",
    "socks",
    "seat",
    "rear",
    "multi",
    "water",
    "bottle",
    "handlebar",
    "cage",
    "clamp",
    "installation",
    "tubeless",
    "tire",
    "lever",
    "saddle",
    "combo",
    "coil",
    "flex",
    "frame",
    "roller",
    "advance",
    "finger",
    "cadence",
    "sensor",
    "transmission",
    "system",
    "with",
    "mini",
    "ultra",
    "lite",
    "power",
}
_plain_words = set(
    "size cỡ màu giá mẫu xe bản tori ai vnd the this that shop bike frame khung theo trong"  # noqa: SIM905
    " việt nam vietnam stripe paypal vnpay momo zalo email".split()
)
_unknown_name = re.compile(
    r"(?<![\w.-])[A-Z][\w'’-]*(?:\s+(?:[A-Z][\w'’.-]*|\d[\w.-]*))+"
    r"|(?<=[\w,] )[A-Z][a-z]{3,}(?![\w-])"
    r"|(?<![\w.-])[A-Z][a-z]{3,}(?=\s+(?:giá|costs?)\b)"
)
# "Escape Disc 3" when the shop only has the Escape Disc 2.
_other_number = re.compile(
    r"\s+(\d{1,2})(?=\s+(?:giá|còn|hết|có|đang|costs?|is|has|are)\b|\s*(?:[:;!?(]|[.,](?!\d)|$))"
)


# "Giá từ 22.900.000 VND, còn Giant Talon 1 ...": the price is of the one before.
_and_then = re.compile(
    r",\s*(?:còn|trong khi(?: đó)?|while|whereas)\s*$", re.IGNORECASE
)

# "Gen 2" of a Gen 3, "Sidetrack III" of a Sidetrack II.
_generation = re.compile(r"\s+(gen\s+\d{1,2}|(?-i:[IVX]{2,4}))\b", re.IGNORECASE)


def _name_runs(name: str) -> Iterator[str]:
    """Every run of words of a product name that can stand for the product."""
    words = name.split()
    for start in range(len(words)):
        for end in range(start + 1, len(words) + 1):
            run = " ".join(words[start:end]).strip(' -"').casefold()
            if " " not in run and (
                run in _generic
                or run == words[0].casefold()
                or not re.match(r"[^\W\d]{4}", run)
            ):
                continue
            if re.search(r"[^\W\d]", run):
                yield run


def sizes_in(text: str) -> set[str]:
    found = {_words.get(size.upper(), size.upper()) for size in _size.findall(text)}
    for match in _numbered_size.finditer(text):
        found.update(re.findall(r"\d{2}(?:\.\d)?", match["list"]))
    return found


@dataclass(frozen=True)
class Item:
    sku: str
    sizes: frozenset[str]
    finish: str
    price: int | None
    available: int
    grams: int | None = None


@dataclass
class Record:
    name: str
    prices: set[int] = field(default_factory=set)
    available: int | None = None
    items: list[Item] = field(default_factory=list)
    told: str = ""
    # Sizes that a search or the maker's chart proved without the variants.
    other_sizes: set[str] = field(default_factory=set)

    @property
    def complete(self) -> bool:
        """The model gets a cut list of variants: a longer one proves no sum and no gap."""
        return len(self.items) < MOST_VARIANTS

    @property
    def sizes(self) -> set[str]:
        return {size for item in self.items for size in item.sizes} | self.other_sizes


@dataclass(frozen=True)
class Mention:
    start: int
    end: int
    slugs: frozenset[str]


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


@dataclass
class Grounding:
    """The records read in this turn. Nothing from an earlier answer counts."""

    products: dict[str, Record] = field(default_factory=dict)
    catalogue: dict[str, str] = field(default_factory=dict)
    skus: dict[str, str] = field(default_factory=dict)
    stores: dict[tuple[str, str], int] = field(default_factory=dict)
    fitting: set[str] = field(default_factory=set)
    charted: set[str] = field(default_factory=set)
    heights: dict[str, tuple[int, int]] = field(default_factory=dict)
    budgets: set[Decimal] = field(default_factory=set)
    percents: set[str] = field(default_factory=set)
    limits: set[Decimal] = field(default_factory=set)
    totals: set[Decimal] = field(default_factory=set)
    proposed: str | None = None
    named: list[str] = field(default_factory=list)
    latest: list[str] = field(default_factory=list)
    focus: str | None = None

    def hear(self, said: str) -> None:
        for match in _amount.finditer(said):
            if (value := amount(match)) is not None:
                self.budgets.add(value)
        self.percents.update(_percent.findall(said))

    def read(self, facts: JsonValue, arguments: object = None) -> None:
        """Keep what a tool answered, with the limits and the size it was asked for."""
        latest: list[str] = []
        for entry in facts if isinstance(facts, list) else [facts]:
            if isinstance(entry, dict):
                latest += self._read_entry(entry)
        if isinstance(arguments, dict):
            for name in ("min_price_vnd", "max_price_vnd"):
                if isinstance(limit := arguments.get(name), int):
                    self.limits.add(Decimal(limit))
            for slug in latest if arguments.get("size") else ():
                self.products[slug].other_sizes |= sizes_in(str(arguments["size"]))
        if latest:
            self.latest = list(dict.fromkeys(latest))
            self.focus = self.latest[0] if len(self.latest) == 1 else None

    def _read_entry(self, entry: dict[str, JsonValue]) -> list[str]:
        match entry:
            case {"slug": str(slug), "name": str(name)}:
                record = self.products.setdefault(slug, Record(name))
                record.told += f" {entry}".casefold()
                price, available = entry.get("from_price_vnd"), entry.get("available")
                if isinstance(price, int):
                    record.prices.add(price)
                if isinstance(available, int):
                    record.available = available
                variants = entry.get("variants")
                if isinstance(variants, list):
                    record.items = [
                        self._item(slug, record, variant)
                        for variant in variants
                        if isinstance(variant, dict)
                    ]
                return [slug]
            case {"sku": str(sku), "available_by_store": dict(stores)}:
                for store, count in stores.items():
                    if isinstance(count, int):
                        self.stores[sku, store] = count
                return [self.skus[sku]] if sku in self.skus else []
            case {"sku": str(sku), "unit_vnd": int(unit)}:
                self.proposed = sku
                if isinstance(quantity := entry.get("quantity"), int):
                    self.totals.add(Decimal(unit * quantity))
                return [self.skus[sku]] if sku in self.skus else []
            case {
                "chart": {"name": str(chart), "ranges": list(ranges)},
                "matches": list(matches),
            }:
                for rows, known in ((ranges, self.charted), (matches, self.fitting)):
                    for row in rows:
                        if isinstance(row, dict):
                            known |= sizes_in(str(row.get("size")))
                for size in cast_list(entry.get("borderline_sizes")):
                    self.fitting |= sizes_in(str(size))
                for row in ranges:
                    match row:
                        case {
                            "size": str(size),
                            "min_cm": int(low),
                            "max_cm": int(top),
                        }:
                            for letter in sizes_in(size):
                                self.heights[letter] = low, top
                for slug, name in self.catalogue.items():
                    if chart.startswith(name):
                        record = self.products.setdefault(slug, Record(name))
                        record.other_sizes |= self.charted
        return []

    def _item(self, slug: str, record: Record, variant: dict[str, JsonValue]) -> Item:
        sku, options = str(variant.get("sku")), variant.get("options")
        price, available = variant.get("price_vnd"), variant.get("available")
        grams = variant.get("weight_grams")
        options = options if isinstance(options, dict) else {}
        size = str(options.get("size") or "")
        self.skus[sku] = slug
        if isinstance(price, int):
            record.prices.add(price)
        return Item(
            sku,
            frozenset(
                sizes_in(size) | set(re.findall(r"^\d{2}(?:\.\d)?(?=\"?$)", size))
            ),
            str(options.get("finish") or "").casefold(),
            price if isinstance(price, int) else None,
            available if isinstance(available, int) else 0,
            grams if isinstance(grams, int) else None,
        )

    def asked_about(self, question: str) -> list[str]:
        """The products that a question names, also misspelled, at most three.

        Two words are needed, from the maker or the model on: "trek fx2", "malin 6".
        """
        said = _spoken(question)
        found: dict[int, tuple[int, set[str]]] = {}
        for slug, name in self.catalogue.items():
            words = _spoken(name)
            for first, start in product((0, 1), range(len(said))):
                pairs = list(zip(words[first:], said[start:], strict=False))
                same = next(
                    (i for i, pair in enumerate(pairs) if not _alike(*pair)), len(pairs)
                )
                run = words[first : first + same]
                if (
                    same < 2
                    or not run[0].isalpha()
                    or len("".join(filter(str.isalpha, run))) < 2
                    or _generic.issuperset(run)
                    # "FX 3" is not the FX 2.
                    or (same < len(pairs) and all(w.isdigit() for w in pairs[same]))
                ):
                    continue
                longest, slugs = found.get(start, (0, set()))
                if same >= longest:
                    kept = slugs if same == longest else set()
                    found[start] = same, kept | {slug}
        named: list[str] = []
        end = 0
        for start, (length, slugs) in sorted(found.items()):
            if start >= end:
                end = start + length
                if len(slugs) == 1:
                    named += slugs - set(named)
        return named[:3]

    def _names(self) -> dict[str, frozenset[str]]:
        """The names of the products that were read, then those of the rest of the shop."""
        names: dict[str, set[str]] = {}
        for slug, record in self.products.items():
            for run in _name_runs(record.name):
                names.setdefault(run, set()).add(slug)
        others: dict[str, set[str]] = {}
        for slug, name in self.catalogue.items():
            if slug not in self.products:
                for run in _name_runs(name):
                    others.setdefault(run, set()).add(slug)
        names = others | names
        # "Shimano" is a maker of parts here, not the one product with it in its name.
        for name in [
            *self.catalogue.values(),
            *(r.name for r in self.products.values()),
        ]:
            names.pop(name.split()[0].casefold(), None)
        names |= {sku.casefold(): {slug} for sku, slug in self.skus.items()}
        return {name: frozenset(slugs) for name, slugs in names.items()}

    def _called(self, slug: str) -> str:
        known = self.products.get(slug)
        return known.name if known else self.catalogue.get(slug, "")

    def _mentions(self, text: str) -> list[Mention]:
        names = self._names()
        if not names:
            return []
        pattern = re.compile(
            r"(?<![\w-])(?:"
            + "|".join(re.escape(name) for name in sorted(names, key=len, reverse=True))
            + r")(?![\w-])",
            re.IGNORECASE,
        )
        return [
            Mention(found.start(), found.end(), names[found[0].casefold()])
            for found in pattern.finditer(text)
            if not found[0][0].islower() and found[0].casefold() in names
        ]

    def unbacked(self, sentence: str) -> Kind | None:
        """What the sentence states that no record of this turn backs."""
        if len(sentence) > 1000:  # An answer has at most 80 words.
            return "length"
        text = clear_amounts(sentence.translate(str.maketrans("", "", "*_`~")))
        if _warranty.search(text) and _length_of_time.search(text):
            return "warranty"
        for clause in _clause.split(text):
            if (
                (percents := set(_percent.findall(clause)))
                and not _measured.search(clause)
                and not (percents <= self.percents and _declined(clause))
                or _offer.search(clause)
                and not _not_offered.search(clause)
                and not (_if_seen.search(clause) and _ask_staff.search(text))
            ):
                return "offer"
        parts: list[tuple[int, list[frozenset[str]]]] = []
        mentions = self._mentions(text)
        for index, mention in enumerate(mentions):
            before = text[mentions[index - 1].end : mention.start] if index else "."
            if _joined.fullmatch(before):
                parts[-1][1].append(mention.slugs)
            else:
                if not parts and self.focus and _and_then.search(text[: mention.start]):
                    parts.append((0, [frozenset({self.focus})]))
                parts.append((mention.start if parts else 0, [mention.slugs]))
        for mention in mentions:
            number = _other_number.match(text, mention.end)
            if number and not any(
                re.search(rf"\b{number[1]}\b", self._called(slug))
                for slug in mention.slugs
            ):
                return "product"
            generation = _generation.match(text, mention.end)
            if generation and not any(
                _bare(generation[1]) in _bare(self._called(slug))
                for slug in mention.slugs
            ):
                return "product"
            text = _blank(text, mention.start, mention.end)
        fallback = self.focus or (
            next(iter(self.products)) if len(self.products) == 1 else None
        )
        if not parts:
            subject = None if _other.search(text) else fallback
            parts = [(0, [frozenset({subject})] if subject else [])]
        for mention in mentions:
            if len(mention.slugs) == 1:
                (slug,) = mention.slugs
                self.named = [*(old for old in self.named if old != slug), slug]
        asked = text.rstrip().endswith("?")
        values: list[Decimal | None] = []
        priced: set[int] = set()
        unmarked = text
        range_ends = -1
        for match in _amount.finditer(unmarked):
            part = max(
                i for i, (start, _) in enumerate(parts) if start <= match.start()
            )
            subjects = {slug for slugs in parts[part][1] for slug in slugs}
            mark = " "
            if match.end() != range_ends and not (
                (range_ends := self._range_end(unmarked, match, subjects)) > 0
                or self._budget(unmarked, match, subjects)
                or self._worked_out(unmarked, match, mentions)
            ):
                mark = chr(0xE000 + len(values))
                values.append(amount(match))
                priced.add(part)
            text = _blank(text, match.start(), match.end(), mark)
        if _ungrounded_amount.search(text) or (
            priced and _compared.search(text) and 1 < len(parts) != len(priced)
        ):
            return "price"
        ends = [*(start for start, _ in parts[1:]), len(text)]
        kinds = [
            self._part(text[start:end], named, values, asked, bool(mentions))
            for (start, named), end in zip(parts, ends, strict=True)
        ]
        named = {slugs for _, group in parts for slugs in group}
        if mentions:
            (only, *others) = named
            self.focus = next(iter(only)) if not others and len(only) == 1 else None
        return next((kind for kind in kinds if kind), None)

    def _budget(self, text: str, match: re.Match[str], subjects: set[str]) -> bool:
        """The visitor's own amount passes as a limit, never as a price or a discount."""
        value = amount(match)
        if value is None or value not in self.budgets | self.limits:
            return False
        before = text[: match.start()]
        opening = re.split(r"[;:]|,(?!\d)", before)[-1]
        if value in self.budgets and _declined(opening):
            return True
        if _reduction.search(text):
            return False
        if (
            value in self.budgets
            and _money_first.fullmatch(opening)
            and _goes_on.match(text, match.end())
        ):
            return True
        words = list(_limit.finditer(before[-24:]))
        if not words:
            # The visitor's "about 60 million" may be passed by a little.
            return bool(_within.search(before)) and self._priced(
                subjects, None, value * Decimal("1.1")
            )
        if words[-1]["budget"] or _nothing_found.search(re.split(r"[,;:]", before)[-1]):
            return True
        # "Under 10 million" is a claim about a product: a price read this turn must agree.
        under = bool(words[-1]["under"]) != bool(_outside.search(opening))
        return self._priced(subjects, *((None, value) if under else (value, None)))

    def _range_end(self, text: str, match: re.Match[str], subjects: set[str]) -> int:
        """Where "10 – 15 million" ends if both are limits that were asked for, or -1."""
        other = _range_goes_on.match(text, match.end())
        top = _amount.match(text, other.end()) if other else None
        if (
            top is None
            or _reduction.search(text)
            or _price_word.search(text[: match.start()])
            or re.search(r"\b(?:là|is)\s*$", text[: match.start()], re.IGNORECASE)
        ):
            return -1
        low, high = amount(match), amount(top)
        known = {low, high} <= self.budgets | self.limits
        return top.end() if known and self._priced(subjects, low, high) else -1

    def _priced(
        self, subjects: set[str], low: Decimal | None, top: Decimal | None
    ) -> bool:
        """Each named product, or else one that was read, has a price in these limits."""
        inside = [
            any(
                (low is None or price >= low) and (top is None or price <= top)
                for price in self.products[slug].prices
            )
            for slug in subjects or self.products
            if slug in self.products
        ]
        return bool(inside) and (all(inside) if subjects else any(inside))

    def _worked_out(
        self, text: str, match: re.Match[str], mentions: list[Mention]
    ) -> bool:
        """The exact difference or sum of two recorded prices, or a proposal's total."""
        start = max(
            (cut.end() for cut in _clause.finditer(text, 0, match.start())), default=0
        )
        cut = _clause.search(text, match.end())
        clause = text[start : cut.start() if cut else len(text)]
        said, value = _difference.search(clause), amount(match)
        if value is None or _price_word.search(text[: match.start()]):
            return False
        if _total.search(clause) and value in self.totals:
            return True
        here = list(
            dict.fromkeys(
                next(iter(mention.slugs))
                for mention in mentions
                if len(mention.slugs) == 1
            )
        )
        pair = here if len(here) > 1 else self.named[-2:]
        prices = {
            slug: min(self.products[slug].prices)
            for slug in pair
            if slug in self.products and self.products[slug].prices
        }
        if len(pair) != 2 or len(prices) != 2:
            return False
        first, second = pair
        if _total.search(clause) and value == prices[first] + prices[second]:
            return True
        if not said or value != abs(prices[first] - prices[second]):
            return False
        if not (said["cheaper"] or said["dearer"]):
            return True
        # Who is said to be cheaper: named in the clause, by its maker alone, or before.
        found = [
            (mention.start - start, next(iter(mention.slugs)))
            for mention in mentions
            if len(mention.slugs) == 1
        ]
        for slug, other in ((first, second), (second, first)):
            maker, rival = (self._called(name).split()[0] for name in (slug, other))
            if maker != rival and (by := re.search(rf"\b{re.escape(maker)}\b", clause)):
                found.append((by.start(), slug))
        named = sorted(place for place in found if place[0] >= 0)
        subject = named[0][1] if named else self.focus
        other = second if subject == first else first
        if subject not in prices:
            return False
        return (prices[subject] < prices[other]) == bool(said["cheaper"])

    def _part(
        self,
        text: str,
        named: list[frozenset[str]],
        values: list[Decimal | None],
        asked: bool,
        mentioned: bool,
    ) -> Kind | None:
        certain = [next(iter(slugs)) for slugs in named if len(slugs) == 1]
        unread = any(not slugs & self.products.keys() for slugs in named)
        records = [self.products[slug] for slug in certain if slug in self.products]
        if len(records) != len(named):
            records = []
        sizes: set[str] = set()
        for clause in _clause.split(_list_comma.sub(" / ", text)):
            told = sizes_in(clause)
            sizes = told or sizes
            kind: Kind | None = None
            if re.search("[\ue000-\uf8ff]", clause) and not (
                records
                and all(
                    self._prices_hold(clause, record, sizes, values)
                    for record in records
                )
            ):
                kind = "price"
            elif not self._counts_hold(clause, records, sizes):
                kind = "stock"
            elif not asked and not _condition.search(clause):
                if not self._stock_holds(clause, records, sizes, mentioned):
                    kind = "stock"
                elif told and not self._sizes_hold(clause, records, told):
                    kind = "size"
            if kind and unread:
                return "product"
            if kind:
                return kind
            if self._claims(clause) and self._stranger(text, records):
                return "product"
        if self._heights_hold(text) and self._weights_hold(text, records):
            return None
        return "size"

    def _heights_hold(self, text: str) -> bool:
        """ "XL (190–200 cm)" must be a row of the size chart that was read.

        "... suits you" needs in addition that the size fits this rider.
        """
        advised = _suits_you.search(text) and not _absent.search(text)
        letters = [(found.end(), found[0].upper()) for found in _size.finditer(text)]
        for row in _heights.finditer(text) if self.heights and letters else ():
            before = [letter for end, letter in letters if end <= row.start()]
            letter = before[-1] if before else letters[0][1]
            if self.heights.get(_words.get(letter, letter)) != (
                int(row[1]),
                int(row[2]),
            ):
                return False
            if advised and _words.get(letter, letter) not in self.fitting:
                return False
        return True

    def _weights_hold(self, text: str, records: list[Record]) -> bool:
        """A weight that is told for a size must be the recorded one of that size."""
        if not (sizes := sizes_in(text)):
            return True
        for found in _kilograms.finditer(text):
            said = Decimal(found[1].replace(",", "."))
            if _carried.search(text[: found.start()]):
                continue
            digits = Decimal(1).scaleb(int(said.as_tuple().exponent))
            if not any(
                (Decimal(item.grams) / 1000).quantize(digits) == said
                for record in records
                for item in record.items
                if item.grams and item.sizes & sizes
            ):
                return False
        return True

    def _claims(self, clause: str) -> bool:
        return bool(
            re.search("[\ue000-\uf8ff]", clause)
            or _in_stock.search(clause)
            or (_stock_words.search(clause) and _count.search(clause))
        )

    def _stranger(self, text: str, records: list[Record]) -> bool:
        """A name that is in no record: the price beside it is not that product's."""
        for store in _stores.values():
            text = store.sub(" ", text)
        for found in _unknown_name.finditer(text):
            words = [
                word
                for word in found[0].rstrip(".").split()
                if word.casefold() not in _plain_words and not _size.fullmatch(word)
            ]
            names = [word for word in words if word[0].isalpha()]
            opens = re.search(r"(?:^|[.,:;(])\s*$", text[: found.start()])
            priced = re.match(r"\s+(?:giá|costs?)\b", text[found.end() :])
            if not names or (opens and len(names) < 2 and not priced):
                continue  # "Còn 7" and "Only 7" open a sentence, they name nothing.
            name = _bare(" ".join(words))
            if not any(
                name in told
                or (opens and len(words) > 1 and name.partition(" ")[2] in told)
                for told in (_bare(record.told) for record in records)
            ):
                return True
        return False

    def _chosen(self, record: Record, text: str, sizes: set[str]) -> list[Item]:
        said = text.casefold()
        finishes = {item.finish for item in record.items if item.finish}
        finishes = {finish for finish in finishes if finish in said}
        finishes = {
            finish
            for finish in finishes
            if not any(finish != other and finish in other for other in finishes)
        }
        return [
            item
            for item in record.items
            if (not sizes or sizes & item.sizes)
            and (not finishes or item.finish in finishes)
        ]

    def _prices_hold(
        self, clause: str, record: Record, sizes: set[str], values: list[Decimal | None]
    ) -> bool:
        chosen = self._chosen(record, clause, sizes)
        prices = (
            {item.price for item in chosen}
            if 0 < len(chosen) < len(record.items)
            else record.prices
        )
        return all(
            values[ord(mark) - 0xE000] in prices
            for mark in re.findall("[\ue000-\uf8ff]", clause)
        )

    def _left(
        self,
        record: Record,
        clause: str,
        sizes: set[str],
        stores: set[str],
        *,
        exact: bool = True,
    ) -> int | None:
        """How many are recorded for the options that the clause names, in these stores."""
        chosen = self._chosen(record, clause, sizes)
        if stores:
            counts = {
                sum(self.stores.get((item.sku, store), 0) for store in stores)
                for item in chosen
                if any((item.sku, store) in self.stores for store in stores)
            }
            return counts.pop() if len(counts) == 1 else None
        if len(chosen) == len(record.items):
            return record.available
        seen = sum(item.available for item in chosen)
        return seen if record.complete or (seen and not exact) else None

    def _counts_hold(self, clause: str, records: list[Record], sizes: set[str]) -> bool:
        clause = _numbered_size.sub(" ", clause)
        if not _stores_in(clause) and not _stock_words.search(clause):
            return True
        for piece in _by_store(clause):
            for match in _count.finditer(piece):
                said = next(value for value in match.groups() if value).casefold()
                count = _counts.get(said) or int(said)
                stores = _stores_in(piece)
                each = None if stores else _each.search(piece)
                if not records or not all(
                    self._each_has(record, clause, sizes, each, count)
                    if each
                    else self._left(record, clause, sizes, stores) == count
                    or (not stores and self._proposed_has(record, clause, sizes, count))
                    for record in records
                ):
                    return False
        return True

    def _each_has(
        self,
        record: Record,
        clause: str,
        sizes: set[str],
        each: re.Match[str],
        count: int,
    ) -> bool:
        """ "Each colour has 4": the sum of every colour among the chosen options is 4."""
        sums: dict[object, int] = {}
        for item in self._chosen(record, clause, sizes):
            group: object = item.sku
            if each["colour"] and not each["both"]:
                group = item.finish
            elif each["size"] and not each["both"]:
                group = item.sizes
            sums[group] = sums.get(group, 0) + item.available
        return record.complete and set(sums.values()) == {count}

    def _proposed_has(
        self, record: Record, clause: str, sizes: set[str], count: int
    ) -> bool:
        """After a proposal "this one" is the proposed option, if no other is named."""
        return len(self._chosen(record, clause, sizes)) == len(record.items) and any(
            item.sku == self.proposed and item.available == count
            for item in record.items
        )

    def _sizes_hold(self, clause: str, records: list[Record], told: set[str]) -> bool:
        if _absent.search(clause) and _weight.search(clause):
            return bool(records) and all(
                told <= record.sizes
                and not any(item.grams for item in self._chosen(record, clause, told))
                for record in records
            )
        if _absent.search(clause):
            return bool(records) and all(
                record.items
                and record.complete
                and not sum(
                    item.available for item in self._chosen(record, clause, {size})
                )
                for record in records
                for size in told
            )
        recommended = _recommended.search(_row_of_chart.sub(" ", clause))
        if recommended or not records:
            return told <= self.fitting or (not recommended and told <= self.charted)
        return all(told <= record.sizes | self.fitting for record in records)

    def _stock_holds(
        self, clause: str, records: list[Record], sizes: set[str], named: bool
    ) -> bool:
        clause = _link_ready.sub(" ", clause)
        gone = bool(_sold_out.search(clause))
        if not gone and not _in_stock.search(clause):
            return True
        if _none_of_a_group.search(clause):
            if not named:
                return True
            gone = True
        stores = _stores_in(clause)
        if not (named or sizes or stores) and _ask_others.search(clause):
            return True
        if not records:
            if named or sizes or stores:
                return False
            if _nothing_found.search(clause):
                return True
            records = [self.products[slug] for slug in self.latest]
        for record in records:
            for size, store in product(sizes or {""}, stores or {""}):
                left = self._left(
                    record,
                    clause,
                    {size} if size else set(),
                    {store} if store else set(),
                    exact=False,
                )
                if left is None or (left == 0) != gone:
                    return False
        return bool(records)


def _stores_in(text: str) -> set[str]:
    return {name for name, words in _stores.items() if words.search(text)}


def _by_store(clause: str) -> list[str]:
    """Cut "2 in Hanoi and 1 in Saigon" so that each count stands with its own store."""
    stores = list(re.finditer(_any_store, clause, re.IGNORECASE))
    count = _count.search(clause)
    if len(stores) < 2 or count is None:
        return [clause]
    count_first = count.start() < stores[0].start()
    cuts = [found.end() if count_first else found.start() for found in stores]
    cuts = [0, *(cuts[:-1] if count_first else cuts[1:]), len(clause)]
    pieces: list[str] = []
    waiting = ""
    for start, end in pairwise(cuts):
        piece = clause[start:end]
        if _count.search(piece):
            pieces.append(waiting + piece)
            waiting = ""
        elif count_first:
            pieces[-1] += piece
        else:
            waiting += piece
    return pieces


def _declined(clause: str) -> bool:
    """A plain refusal. "I cannot go below 10 million" would offer 10 million."""
    return bool(_refused.search(clause)) and not (
        _limit.search(clause) or _further.search(clause)
    )


def _spoken(text: str) -> list[str]:
    return re.findall(r"[^\W\d_]+|\d+", plain(text))


def _alike(word: str, said: str) -> bool:
    if word == said:
        return True
    if not word.isalpha() or min(len(word), len(said)) < 4:
        return False
    return SequenceMatcher(None, by_ear(word), by_ear(said)).ratio() >= 0.85


def _bare(text: str) -> str:
    """Words between single spaces, so that "UY 50" is found in "UY (50-57cm)"."""
    return f" {' '.join(re.findall(r'\w+(?:[.]\w+)*', text.casefold()))} "


def cast_list(value: JsonValue) -> Iterator[JsonValue]:
    if isinstance(value, list):
        yield from value


def _blank(text: str, start: int, end: int, mark: str = " ") -> str:
    return text[:start] + mark + " " * (end - start - 1) + text[end:]
