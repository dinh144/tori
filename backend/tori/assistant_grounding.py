"""Check what an answer says about the goods against their records.

The check is strict: a price, a stock, a size or a weight must be tied to a product and its
record. The assistant writes a sentence again when it cannot be, also when it happens to be
true. What concerns the rules of the shop stands in assistant_rules.py.
shortcut: one unknown word that opens a sentence is seen as a product only right before
"giá" or "costs", add a brand list if the live run shows other forms.
"""

import re
from collections import Counter, defaultdict
from collections.abc import Iterator
from copy import copy
from dataclasses import dataclass, field
from decimal import Decimal
from itertools import chain, combinations, pairwise, product
from math import inf

from pydantic import JsonValue

from tori.assistant_privacy import clear_amounts
from tori.assistant_rules import (
    Kind,
    Rules,
    Span,
    amount,
    amounts_in,
    as_price,
    clauses,
    counted,
    currencies,
    fee_words,
    in_digits,
    money,
    negated,
    quantities,
    rounded,
    rows_in,
    sending,
    sent_bike,
    span,
    spelled,
    stores,
    without_refused,
)
from tori.assistant_specs import part_makers, specs_hold

_ungrounded_amount = re.compile(
    r"\b(?:giá|price|costs?|priced|giảm|discount)\s*(?:là|is|at|of|:|còn|chỉ|only|khoảng|about|tầm)*\s*\d+"
    r"(?![\d.,]*\s*(?:xe|mẫu|chiếc|sản phẩm|loại|tốc độ|màu|cỡ|size|inch|bikes?|models?"
    r"|products?|speeds?)\b)"
    rf"|\b(?:{spelled})\s+(?:triệu|nghìn|ngàn|đồng(?! hồ)|củ|million|thousand|dollars?|dong)\b",
    re.IGNORECASE,
)
_limit = re.compile(
    r"(?P<under>dưới|không quá|tối đa|đến|tới|(?:rẻ|thấp|ít|không) hơn|vnd\s*-|under|below|up to|within|less than|at most)"
    r"|(?P<over>trên|hơn|từ|over|above|more than|at least)"
    r"|(?P<budget>ngân sách|budget)",
    re.IGNORECASE,
)
_nothing_found = re.compile(
    r"\b(?:không có|chưa có|không còn|không tìm thấy|chưa tìm thấy|no(?! (?:problem|worries|doubt))|none|nothing"
    r"|don't have|do not have|(?:couldn't|could not|didn't|did not) find)\b",
    re.IGNORECASE,
)
# "No helmet under 1 million" and "under 1 million there is no helmet". With one word more,
# as in "no helmet for adults", it is about fewer of them.
_none = (
    r"(?:\b(?:không|chưa) (?:có|bán)(?: sẵn| bán)?(?: (?:mẫu|chiếc|loại))? (\w+)"
    r"(?: bảo hiểm| đạp)*(?: nào)?|(?:\bno|(?:\bnot|n['’]t) (?:have|sell)(?: any)?) (?:bike )?(\w+))"
)
_under = r"(?:dưới|không quá|under|below)\s*$"
_none_before = re.compile(rf"{_none}(?: (?:có )?giá| priced)? {_under}", re.IGNORECASE)
_none_after = re.compile(
    r"\W*(?:(?:thì|shop|tori|mình|bên|cửa hàng|hiện|đang|we|there|is|are|have)\W+)*"
    rf"{_none}\s*(?:[,.!]|$)",
    re.IGNORECASE,
)
_bikes = re.compile(r"xe|bikes?|bicycles?", re.IGNORECASE)
_anything = re.compile(
    r"gì|món|thứ|đồ|hàng|sản|items?|products?|goods|thing", re.IGNORECASE
)
_left_of_it = re.compile(
    r"\b(?:dư|thừa|còn lại|tiết kiệm|left|spare|under|below|within)\b", re.IGNORECASE
)
_beyond_it = re.compile(
    r"\b(?:thiếu|vượt|quá|hơn|over|above|short|exceeds?)\b", re.IGNORECASE
)
_reduction = re.compile(
    r"\b(?:giảm|khuyến mãi|tặng|hoàn|discount|off|refund|voucher|sale)\b", re.IGNORECASE
)

# "Với 16 triệu, ..." and "Với 4 - 5 triệu, ..." open with the visitor's money and go on to
# something else.
_to = r"\s*(?:-|–|đến|tới|to)\s*"
_money_first = re.compile(
    r"\s*(?:(?:với|trong|(?:tầm|khoảng|mức)(?: giá)?|ngân sách"
    r"|with|for|around|about|a|budget|of)\s+)+"
    rf"(?:[\d.,]+\s*(?:{currencies})?{_to})?",
    re.IGNORECASE,
)
_goes_on = re.compile(
    rf"(?:{_to}[\d.,]+\s*(?:{currencies})?)?"
    r"\s*(?:,|thì\b|bạn\b|mình\b|you\b)(?!\s*(?:giá|là|price)\b)\s*\w",
    re.IGNORECASE,
)
# "Vâng, đúng rồi bạn" and "Yes, you can": nothing but the question says what is meant.
_bare_yes = re.compile(
    r"\W*(?:dạ\W+)?(?:(?:vâng|đúng|được|có|(?:vẫn )?còn(?: hàng)?|chuẩn|chính xác|ok\w*|yes|yeah|yep|sure|right|correct"
    r"|of course|exactly)(?:\s+(?:rồi|vậy|thế|ạ|nha|nhé|nhe|nè|bạn|anh|chị|em|chứ|luôn|đó|ơi|mà"
    r"|nhớ|đúng|it (?:is|does|can)|we (?:do|can)|you can|there is|that[’']s right))*"
    r"\s*(?:$|[,.;:!])\s*)+",
    re.IGNORECASE,
)
# What turns a statement into a question: "còn size S không", "giá 17 triệu phải không".
_asking = re.compile(
    # Blanks belong to one place only, or a row of them takes forever.
    r"(?:[\s,]+(?:(?:phải|đúng|có)\s*)?(?:không|ko|hông|hong|khong|k|chưa|hả|ha|à|nhỉ|vậy|shop|ạ"
    r"|bạn|ad|em|anh|chị))+$",
    re.IGNORECASE,
)
# What a product weighs, holds or lasts, each in the smallest unit of its kind.
_measures = {
    ("g", 1): r"g|gr|grams?",
    ("g", 1000): r"kg|kí|ký|cân|ki-?lo\w*",
    ("g", 453.592): r"lbs?|pounds?",
    ("mm", 1): r"mm",
    ("mm", 10): r"cm",
    ("km/h", 1): r"km/h|km/giờ|kph",
    ("km", 1): r"km",
    ("psi", 1): r"psi",
    ("bar", 1): r"bar",
    ("s", 1): r"giây|seconds?",
    ("age", 1): r"tuổi|years? old|year-olds?",
    ("ml", 1): r"ml",
    ("ml", 1000): r"l|lít|lit(?:er|re)s?",
    ("Wh", 1): r"wh",
    ("mAh", 1): r"mah",
    ("lumen", 1): r"lm|lumens?",
}
_measure = re.compile(
    r"(?<![\w.,/×-])(\d+(?:[.,]\d+)?)(?:\s*(?:-|–|đến|tới|to)\s*(\d+(?:[.,]\d+)?))?[\s-]*"
    rf"(?:{'|'.join(f'({words})' for words in _measures.values())})(?!\w)",
    re.IGNORECASE,
)
# Whose weight it is, when the visitor has told a number.
_yours = re.compile(r"\b(?:bạn|anh|chị|em|người|với|you|your|riders?)\b", re.IGNORECASE)
_it = re.compile(
    r"\s{4,}|\b(?:xe|nó|chiếc|mẫu|con|bình|đèn|pin|it|bike|battery|frame)\b",
    re.IGNORECASE,
)
_reaches = re.compile(
    r"\b(?:đi|chạy) được|\blần sạc|\bper charge|\brange\b", re.IGNORECASE
)
_powered = re.compile(r"\b(?:sạc|pin|charg\w*|battery)\b", re.IGNORECASE)
_every_so_often = re.compile(r"\b(?:mỗi|một lần|định kỳ|every|once)\b", re.IGNORECASE)
_proof = re.compile(r"\bIP\s?[X\d]\d\b")
_joined = re.compile(r"(?:\s|,|/|&|\b(?:và|với|hoặc|hay|cùng|and|or|with)\b)*")
_other = re.compile(r"\b(?:kia|còn lại|other)\b", re.IGNORECASE)
_against = r"so với|versus|vs\.?|compared (?:to|with)"
_all_of_them = re.compile(
    r"\b(?:mọi|tất cả|các|những|khác|other|all|every|each|any)\b", re.IGNORECASE
)
_every_one = re.compile(
    r"\b(?:mọi|tất cả(?: các)?|all|every)\s+(?:(?:xe(?: đạp)?|mẫu|chiếc|con|the|of)\s+)*$",
    re.IGNORECASE,
)
_hours_first = re.compile(r"\w*hours\w*['\"]?: (\d+)")
_than = re.compile(
    rf"\b(?:hơn|than|{_against})\s+(?:(?:chiếc|con|mẫu|xe|cái|dòng|the|a)\s+)*$",
    re.IGNORECASE,
)
_price_of_the_other = re.compile(rf"\b(?:{_against})\s+(?:giá\s+)?$", re.IGNORECASE)
# From here on a sentence goes on about A. What stands in brackets after B is still B's,
# unless it sets the two against each other: "(14.790.000 so với 19.900.000)".
_both = rf"\((?=[^)]*\b(?:{_against})\b)"
_more_or_less = re.compile(
    r"\b(?:hơn|chênh\w*|(?:light|heavi|long|short|wid|bigg|small)er|more|less)\b[^,.;:]*$",
    re.IGNORECASE,
)
_goes_back = re.compile(
    rf"(?:\s*(?!{_both})\([^)]*\))?.*?(?:[,;:](?!\d)|{_both}"
    r"|\b(?:ở (?:chỗ|điểm)|vì|nhờ|do|nên|thì|nhưng|because|in that|since|but)\b)",
    re.IGNORECASE | re.DOTALL,
)
# Handlebars can be higher, too: such words count only next to "giá" or a sum.
_sum_next = rf"(?=[^,;:]{{0,45}}?\d[\d.,]*\s*(?:{currencies}))"
_near = r"[^,.;:]{0,45}?"
_costs = {
    1: re.compile(
        rf"\b(?:đắt|mắc) hơn\b|\bgiá\b{_near}\b(?:cao|nhỉnh) hơn\b"
        rf"|\b(?:cao|nhỉnh) hơn\b{_sum_next}|\b(?:more expensive|dearer|pricier)\b"
        rf"|(?:\bcosts?|vnd|₫)\s+more\b|\bhigher price\b|\bprice\b{_near}\bhigher\b",
        re.IGNORECASE,
    ),
    -1: re.compile(
        rf"\brẻ hơn\b|\bgiá\b{_near}\b(?:thấp|mềm|tốt|dễ chịu) hơn\b"
        rf"|\bthấp hơn\b{_sum_next}|\b(?:less expensive|cheaper)\b"
        rf"|(?:\bcosts?|vnd|₫)\s+less\b|\blower price\b|\bprice\b{_near}\blower\b",
        re.IGNORECASE,
    ),
    0: re.compile(
        r"\bchênh(?: lệch)?(?: nhau)?\b|\bdiffer(?:ence)?(?: is| of| by)\b",
        re.IGNORECASE,
    ),
}
# "Đạp nhẹ hơn" is about riding it.
_weights = {
    1: re.compile(r"\bnặng hơn\b|\bheavier\b", re.IGNORECASE),
    -1: re.compile(
        r"(?<!giá )(?<!đạp )(?<!chạy )(?<!phí )\bnhẹ hơn\b|\blighter\b", re.IGNORECASE
    ),
}
# "The cheapest", unless it is the cheapest of those with something.
_superlative = re.compile(
    r"\b(?:rẻ|đắt|mắc|nhẹ|nặng) nhất\b|\b(?:cheapest|dearest|most expensive|lightest|heaviest)\b",
    re.IGNORECASE,
)
# Makers record how far a charge takes a bike at best. "About 90 km" makes it the rule.
_range = re.compile(
    r"\d\s*km\b[^.;]*\b(?:mỗi|một|1|per|a|each) (?:lần )?(?:sạc|charge)\b",
    re.IGNORECASE,
)
_at_most = re.compile(
    r"\b(?:tối đa|nhiều nhất|lên (?:đến|tới)|đến|tới|up to|at (?:most|best)|max\w*)\b"
    r"|\b(?:không|chưa|not)\b|n['’]t\b",
    re.IGNORECASE,
)
# "If you want a lighter one, take the Sirrus" still says that the Sirrus is lighter.
_wish = re.compile(
    r"\b(?:nếu|khi) (?:(?:bạn|anh|chị|em|mình) )?(?:muốn|cần|thích)\b"
    r"|\bif you(?:['’]d)? (?:want|need|prefer|like)\b",
    re.IGNORECASE,
)
_weight_words = re.compile(r"nhẹ|nặng|lightest|heaviest", re.IGNORECASE)
_highest = re.compile(r"đắt|mắc|nặng|dearest|expensive|heaviest", re.IGNORECASE)
_category = re.compile(
    r"\b(?:phố|đô thị|đi làm|điện|gấp|địa hình|leo núi|đường trường|đua|trẻ em|cho bé"
    r"|gravel|mtb"
    r"|pho|di lam|dien|gap|dia hinh|leo nui|duong truong|dua|tre em|cho be"
    r"|city|electric|e-?bikes?|folding|mountain|road|kids?|children)\b",
    re.IGNORECASE,
)
_among = re.compile(
    r"\b(?:có|với|dưới|trên|tầm|khoảng|còn|cỡ|size|màu|hai|ba|những|các|with|that|under|over|of (?:the|these))\b|\d(?!\d*[\s-]*(?:tốc độ|speed))",
    re.IGNORECASE,
)
# "The cheapest, at 14.79 million" and "the lightest with 8.2 kg" narrow nothing.
_told_value = re.compile(
    rf"(?:\b(?:với|từ|chỉ|khoảng|chừng|giá|là|at|with|from|only|about)\s+)*"
    rf"\d[\d.,]*\s*(?:kg|gram?s?\b|{currencies})",
    re.IGNORECASE,
)
_whole_shop = re.compile(
    r"\bnhất (?:(?:của|trong|ở|cả|toàn|tại|bộ|xe|người lớn) )*(?:shop|cửa hàng|tori)\b"
    r"|\b(?:in|of) (?:the|our) (?:whole )?(?:shop|store)\b",
    re.IGNORECASE,
)
_by = re.compile(
    r"\s*(?:(?:nhau|là|khoảng|tầm|chừng|gần|hơn|đúng|đến|tới|by|about|around|nearly|over)\s+)*",
    re.IGNORECASE,
)
# "The others all cost more" and "it does not cost more" are not told of these two.
_not_these = re.compile(
    r"\b(?:khác|còn lại|nào|không|chưa|others?|any|every|no|not)\b|n['’]t\b",
    re.IGNORECASE,
)
_own_limit = re.compile(
    r"\s*(?:\d|ngân sách|mức|tầm|dự kiến|(?:than )?(?:your|the) budget)",
    re.IGNORECASE,
)
_piece = r"(?:chiếc|cái|đôi|bộ|sản phẩm|units?|pieces?|pairs?|left|in stock|available)"
_letters = r"XXS|2XS|XS|[2-4]XL|XXL|XL|M/L|ML|S|M|L"
_size = re.compile(
    rf"(?<![\w/'’.-])(?<!\d )(?:(?-i:{_letters})|(?<=size )(?:{_letters})|(?<=cỡ )(?:{_letters}))(?![\w/'’-])"
    rf"|(?<![\w-])(?<!too )(?:small|medium|large)(?![\w-])",
    re.IGNORECASE,
)
_numbered_size = re.compile(
    r"\b(?:sizes?|cỡ|khung|frames?)\s*(?:là|is|are|:|số)?\s*"
    r"(?P<list>\d{2}(?:\.\d)?(?:\s*(?:/|-|và|hoặc|hay|đến|or|and|to)\s*\d{2}(?:\.\d)?)*)"
    r"(?![\w.,]*\d|\w|\s*(?:inch|cm|mm|kg|kí|ký|[\"”x×%]))",
    re.IGNORECASE,
)
_words = {"SMALL": "S", "MEDIUM": "M", "LARGE": "L"}
_list_comma = re.compile(
    rf"(?<=[\w\"])\s*,\s*(?=(?:{_letters}|\d{{2}}(?!\s+(?:ở|tại|in|at|{_piece})\b))\b(?![.,]?\d))"
)
_recommended = re.compile(
    r"\b(?:cao|tall|height|hợp|vừa|nên (?:chọn|lấy|đi|mua|dùng|thử)|bạn nên|gợi ý|thử"
    r"|fits?|suits?|suggests?|try|recommend\w*|should)\b",
    re.IGNORECASE,
)
# Once the visitor has told a height, taking a size means that it fits.
_taken = re.compile(
    r"\b(?:(?<!lựa )chọn|lấy|đi (?:size|cỡ)|(?:perfect|right|ideal) for)\b",
    re.IGNORECASE,
)
# "Không thể nói cỡ L có vừa không" and "cỡ L không vừa" advise nobody to take that size.
_not_advised = re.compile(
    r"\b(?:(?:không|chưa) (?:thể|biết|rõ|chắc|dám|nói|xác nhận)|can(?:no|')t"
    r"|not (?:sure|know|confirm))\b.*"
    r"|\b(?:cho (?:mình|em|shop)|tell me|let me know)\b.*"
    r"|\b(?:cỡ|size)\s+\S+[^,;]{0,40}?\b(?:không|chưa|not|n't)\b(?! (?:có|còn)\b).*",
    re.IGNORECASE,
)
# How a product reaches the visitor. A clause about other goods says nothing of this one.
_delivered = re.compile(
    r"\b(?:(?:có |được )?(?:giao|ship)(?: hàng)?(?: tận nơi)? (?:được|hoặc|hay|toàn quốc)"
    r"|(?:giao|ship)(?: hàng)?(?: về)? tận|có giao|(?:can be|is) delivered"
    r"|delivery (?:or|available)|(?:can|will|do|[’']ll) (?:ship|deliver))\b",
    re.IGNORECASE,
)
# Where the name of a product stood, with what kind of thing it is.
_name_gap = re.compile(r"(?:\b(?:xe|chiếc|mẫu|con|mũ|đèn|áo)\s)?\s{4,}")
_sent_somewhere = re.compile(
    r"\b(?:giao|ship|gửi)\b.*\b(?:được|về|tới|đến)\b", re.IGNORECASE
)
# The product of the talk, where a sentence does not name it.
_this_one = re.compile(
    r"\b(?:xe|chiếc|mẫu|con|món|cái) (?:này|đó|nè)\b|\bnó\b|\bit\b", re.IGNORECASE
)
_pickup_only = re.compile(
    r"\b(?:chỉ (?:nhận|lấy|đến lấy|tới lấy) (?:tại|ở)|(?:không|chưa) (?:có )?(?:giao|ship)|pickup only|(?:not|n't|cannot) (?:be )?delivered)\b",
    re.IGNORECASE,
)
_other_goods = re.compile(
    r"\b(?:còn|hai|ba|cả|các|những|kho[aá]|khóa|đèn|mũ|nón|xe(?! (?:này|đó|nè))|món|đơn"
    r"|both|all|others?|orders?)\b",
    re.IGNORECASE,
)
# "Both" are the last ones that the answer has named.
_several = {
    2: re.compile(
        r"\b(?:both|cả hai|hai (?:xe|mẫu|món|chiếc|loại|cái|khóa|khoá|đèn|mũ))\b",
        re.IGNORECASE,
    ),
    3: re.compile(
        r"\b(?:all three|cả ba|ba (?:xe|mẫu|món|chiếc|loại|cái|đèn|mũ))\b",
        re.IGNORECASE,
    ),
}
_each_one = re.compile(r"\b(?:cả hai|cả ba|đều|both|all)\b", re.IGNORECASE)
# What stands before the maker of a part.
_uses = re.compile(
    r"\b(?:dùng(?: (?:yên|lốp))?|đề|phanh|động cơ|truyền động|đùi|líp|xích|phuộc|sang số"
    r"|uses?|with|has|by)\s+$",
    re.IGNORECASE,
)
_each = re.compile(r"\b(?:mỗi|từng|đều|each|nào cũng)\b", re.IGNORECASE)
_goods_word = re.compile(
    r"\b(?:xe|mẫu|món|cái|chiếc|con|hàng|sản phẩm|cỡ|size|màu|mũ|đèn|kho[aá]|khóa|lốp|găng"
    r"|áo|it|they|them|this|these|both|bikes?|helmets?|models?|products?|items?|stock)\b",
    re.IGNORECASE,
)
_blue, _green = (
    "blue|navy|teal|deep sea|pacific",
    "green|matcha|olive|fern|forest|spruce|aloe|teal",
)
# What people call a colour, and how a finish of that colour is called in a record.
_colours = {
    re.compile(rf"\b(?:{words})\b", re.IGNORECASE): re.compile(finish)
    for words, finish in {
        r"đen|black|mau den": "black|stealth|đen",
        r"trắng|white|mau trang": "white|milk|trắng",
        # SRAM RED is a part.
        r"đỏ|(?-i:[Rr]ed)|mau do": "red|crimson|đỏ",
        r"xanh (?:dương|lam|(?:nước )?biển)|blue|navy": _blue,
        r"xanh (?:lá(?: cây)?|lục|rêu|ngọc)|green": _green,
        r"xanh": f"{_blue}|{_green}|xanh",
        r"vàng|yellow|mau vang": "yellow|gold|vàng",
        r"cam(?! kết)|orange|mau cam": "orange|cam",
        r"hồng|pink|mau hong": "pink|blush|hồng",
        r"tím|purple|violet|mau tim": "purp|violet|berry|plum|tím",
        r"xám|màu ghi|gr[ae]y|mau xam": "gr[ae]y|steel|smoke|titanium|fog|dolomite|xám",
        r"(?:màu|mau) (?:bạc|bac)|silver": "silver|chrome|steel|metal|bạc",
        r"nâu|brown|mau nau": "brown|bronze|tea|nâu",
    }.items()
}
# "Wear yellow at night" is no colour of the bike.
_dress = re.compile(
    r"\b(?:áo|quần|mặc|phản quang|đèn|chớp|wear\w*|clothes|jackets?|reflective|lights?)\b",
    re.IGNORECASE,
)
_only = re.compile(r"\b(?:chỉ (?:còn|có)|(?<!pickup )only|just)\b", re.IGNORECASE)
_few = re.compile(
    r"\bcòn(?: lại)? (?:vài|mấy|ít(?! nhất)|một ít)\b(?! (?:mẫu|loại|lựa chọn|màu|cỡ|size))"
    r"|\b(?:sắp|gần) hết hàng\b|\b(?:only a )?few left\b|\balmost (?:gone|sold out)\b",
    re.IGNORECASE,
)
_each_store = re.compile(
    r"\b(?:mỗi|từng|each|every|both) (?:cửa hàng|nơi|kho|stores?|shops?)\b",
    re.IGNORECASE,
)
# "Each size" is not "each store".
_of_every = {
    key: re.compile(
        rf"\b(?:(?:mỗi|từng|each|every) (?:{words})|(?:{words}) nào cũng)\b",
        re.IGNORECASE,
    )
    for key, words in {"sizes": "size|cỡ", "finish": "màu|bản|colou?r"}.items()
}
_kilograms = re.compile(r"(\d+(?:\.\d+)?)\s*kg", re.IGNORECASE)
_how_many = re.compile(
    rf"(?<![\w.,/-])(?P<number>\d{{1,3}}|{'|'.join(counted)})\s+"
    r"(?:(?P<colour>màu|colou?rs?)|(?P<size>cỡ|size|sizes)"
    r"|(?:mẫu|dòng|loại|models?(?: of)?)\s+(?:(?P<bike>xe|bikes?)|(?P<helmet>mũ|nón|helmets?)))\b",
    re.IGNORECASE,
)
_below = re.compile(
    rf"[^.,;\d]{{0,16}}\b(?:dưới|không quá|under|below)\s+[\d.,]+\s*(?:{currencies})",
    re.IGNORECASE,
)
_no_claim = re.compile(
    r"\b(?:chưa|hay không|muốn|thích|không (?:ghi|rõ|biết|chắc|thấy)|want|prefer|whether"
    r"|not (?:recorded|sure|listed))\b",
    re.IGNORECASE,
)
# What may come fitted on a bike: what an answer calls it, and what a record does.
_parts = {
    r"baga|racks?|carriers?": r"\b(?:rack|carrier|baga)",
    r"chắn bùn|fenders?|mudguards?": r"\b(?:fender|mudguard|chắn bùn)",
    r"chân chống|kickstands?": r"\b(?:kickstand|chân chống)",
    r"đèn|lights?": r"\b(?:lights?\b|lighting|lamp|đèn)",
    r"chuông|bells?": r"\b(?:bell\b|chuông)",
    r"bàn đạp|pedals?": r"\b(?:pedal|bàn đạp)",
    r"bánh phụ|training wheels?": r"\b(?:training wheel|bánh phụ)",
}
_fitted = re.compile(
    r"\b(?:(?:có|gắn|lắp|trang bị|kèm) sẵn|trang bị|đi kèm|kèm theo|có kèm"
    r"|comes? with|fitted with|equipped with|includes?)\b"
    rf"(?P<parts>[^.;:!?]*?\b(?:{'|'.join(_parts)})\b[^.;:!?]*)"
    rf"|\bcó (?P<between>[^.;:!?]*?\b(?:{'|'.join(_parts)})\b[^.;:!?]*?) sẵn\b",
    re.IGNORECASE,
)
_place_for_it = re.compile(r"\b(?:chỗ|vị trí|ngàm|lỗ|điểm|mounts?)\b", re.IGNORECASE)
# "We do not sell the Marlin 5" is right for whatever is in no record.
_denied = re.compile(
    r"\b(?:(?:không|chưa|ko) (?:có|bán|nhập)"
    r"|(?:do(?:es)? not|do(?:es)?n['’]t) (?:sell|have|carry|stock))\s+"
    r"(?:(?:mẫu|xe|chiếc|loại|dòng|the|an?|any)\s+){0,2}"
    r"(?P<name>(?-i:[A-Z])[\w'’-]*(?:\s+(?:(?-i:[A-Z])|\d)[\w.'’-]*)*)"
    r"(?P<whole>\s*(?:[.,;:!?)]|$|(?:nhưng|mà|nên|but|so)\b))?",
    re.IGNORECASE,
)
_condition = re.compile(
    r"\b(?:nếu|kiểm tra|if|whether)\b|\bcòn (?:hàng )?(?:không|ko|hay)\b",
    re.IGNORECASE,
)
_sold_out = re.compile(
    r"\b(?:hết(?= (?:hàng|size|cỡ|màu|rồi|mất|sạch)\b| ?(?:[.,;!?)]|$))|không còn|chưa có hàng|không có hàng|không (?:có )?sẵn|out of stock|sold out|unavailable"
    r"|(?:not|isn't|aren't) (?:currently )?(?:available|in stock)|no longer|none left)\b",
    re.IGNORECASE,
)
_in_stock = re.compile(
    r"\b(?:còn hàng|còn đủ|còn (?:size|cỡ|màu)|có sẵn|sẵn hàng|có hàng|in stock|available)\b",
    re.IGNORECASE,
)
# "No electric bike ..." is about a group, not about the product of the page.
# "The Stores page shows what is in stock" and "xem hàng còn ở trang Cửa hàng".
_seen_there = re.compile(r"\b(?:shows?|see|xem)\b", re.IGNORECASE)
_none_of_a_group = re.compile(
    r"\b(?:không|chưa) (?:có|còn|tìm thấy)\b[^,.;:]*\bnào\b"
    r"|\b(?:no|any)\s+(?:[\w-]+\s+){0,3}(?:bikes?|helmets?|models?|products?|items?)\b",
    re.IGNORECASE,
)
_absent = re.compile(
    r"\b(?:không|chưa|hết|no|not|without|out of|sold out)\b|n't\b", re.IGNORECASE
)
_so_many = re.compile(
    rf"(?<![\d.,])\b(\d{{1,2}}|{'|'.join(counted)})\s*(?:(?:{_piece}|xe|mũ|nón|đèn|kho[aá]"
    r"|khóa|áo|lốp|bình|món|bikes?|helmets?|x)\b|(?=\s{3,}))",
    re.IGNORECASE,
)
_any_store = "|".join(words.pattern for words in stores.values())
# In words only right after "còn" or "only": "một chiếc xe" is no count.
_count = re.compile(
    rf"(?<![\w.,/#-])(?<!kèm )(?<!with )(?P<value>\d{{1,4}})(?:\s*(?:xe|bikes?))?\s*{_piece}\b"
    rf"|\b(?:còn(?: lại)?|only|just)\s+(?:(?:mỗi|chỉ|đúng|có)\s+)*(?P<spelled>{'|'.join(counted)})\s+(?:chiếc|cái|đôi|units?|pieces?|pairs?|left|in stock)\b"
    rf"|(?<![\w.,/#-])(?P<at>\d{{1,4}})\s+(?:ở|tại|in|at)\s+(?:(?:cửa hàng|kho|tp\.?|thành phố)\s*)*(?:{_any_store})"
    r"|\b(?:có|have|has|got|are)\s+(?P<named>\d{1,4})(?=\s{4,})"
    r"|\b(?:còn(?: lại)?|tồn(?: kho)?|only|stock)\s*(?:là|is|:|có|đúng|khoảng|about|just)*\s*(?P<left>\d{1,4})"
    r"(?![\w%\"”]|[.,]\d|\s*(?:mẫu|màu|loại|cỡ|size|phiên|cửa|lựa|models?|colou?rs?|options?|stores?"
    r"|kg|g|mm|cm|km|giờ|phút|ngày|tiếng|năm|tháng|hours?|days?|years?|months?|psi|bar|tốc)\b)",
    re.IGNORECASE,
)
# "Shop có 100 chiếc Escape".
_owned = re.compile(
    r"\b(?:đang|hiện|vẫn|shop|tori|mình|hàng) có\s+\d"
    r"|\b(?:we|shop|store)\s+(?:currently\s+)?(?:have|has|got)\s+\d|\bthere are\s+\d",
    re.IGNORECASE,
)
_stock_words = re.compile(
    r"\b(?:còn|tồn|kho|sẵn|stock|left|available)\b", re.IGNORECASE
)
# Words that many product names share: alone they do not name a product.
generic = {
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
_bike = r"xe (?:đạp |dap )?"
_light = r"đèn|lights?|(?:bo|cai|mua|them|gan|lap) den|den (?:truoc|sau|xe|pin|led|nao)"
# What people call a kind of goods, and the start of the type that holds it. Without
# accents some words are others ("den" is black and to, too), so they need company there.
kinds = {
    "bike/city": rf"{_bike}(?:thành |thanh )?(?:phố|pho)|đô thị|do thi|đi (?:làm|học|phố)|di (?:lam|hoc|pho)|city bikes?|commut\w+",
    "bike/e-bike": rf"{_bike}(?:điện|dien)|trợ lực|tro luc|e-?bikes?|electric",
    "bike/folding": rf"{_bike}(?:gấp|gap)|gấp gọn|gap gon|folding",
    "bike/gravel": r"gravel|sỏi|(?:duong|da) soi|soi da",
    "bike/kids": r"trẻ (?:em|con)|tre (?:em|con)|em bé|em be|cho bé|cho be|(?:con|cháu|chau) (?:trai|gái|gai)|(?:lớp|lop) \d+|\d+ (?:tuổi|tuoi)|kids?|child\w*",
    "bike/mtb": r"địa hình|dia hinh|leo núi|leo nui|mtb|mountain",
    "bike/road": rf"{_bike}(?:đua|dua|cuộc|cuoc)|đường trường|duong truong|road bikes?",
    "helmet": r"mũ|nón|mu|non (?:bao hiem|nao|gi|xe)|(?:cai|mua|doi) non|helmets?",
    "accessory/bag": r"túi|(?:cai|mua|them) tui|tui (?:dung|xe|treo|deo|nao)|bags?",
    "accessory/bottle": r"bình nước|gọng bình|binh nuoc|gong binh|bottles?",
    "accessory/fender": r"chắn bùn|chan bun|fenders?|mudguards?",
    "accessory/front-light": rf"{_light}|headlights?",
    "accessory/light-set": rf"{_light}|headlights?",
    "accessory/rear-light": rf"{_light}|taillights?",
    "accessory/lock": r"kho[aá]|khóa|locks?",
    "part/pedals": r"bàn đạp|pê đan|ban dap|pe dan|pedals?",
    "part/saddle": r"yên(?! tâm)|(?:cai|mua|doi|thay) yen|yen (?:xe|nao|em)|saddles?",
    "part/tyre": r"lốp|vỏ xe|lop(?! \d)|vo xe|tires?|tyres?",
    "tool/floor-pump": r"bơm|bom|pumps?",
    "tool/mini-pump": r"bơm|bom|pumps?",
    "tool/multi-tool": r"dụng cụ|đồ nghề|dung cu|do nghe|tools?",
    "tool/tyre": r"móc vỏ|nạy|cạy|vá|moc vo|tyre levers?|tire levers?",
    "wear/gloves": r"găng|gang(?: tay)?|gloves?",
    "wear/jersey": r"áo|ao|jerseys?",
    "wear/socks": r"tất(?! cả)|vớ|doi (?:tat|vo)|socks?",
    "electronics": r"đồng hồ|gps|cảm biến|dong ho|cam bien|computers?|sensors?",
}
# "The lock is 490k": goods that are only called by their kind, right before a sum. What
# they are for ("for children", "to ride to work") is no name.
_kind_before_sum = re.compile(
    rf"(?<![\w-])(?!(?:đi|di|cho|con|cháu|chau|lớp|lop|\d+)\b)"
    rf"(?:{'|'.join(dict.fromkeys(kinds.values()))}|xe(?=\s+(?:giá\s+)?\d))(?![\w-])"
    r"(?=(?:\s+(?!(?:dưới|trên|không quá|under|below|over)\b)[^\W\d]+){0,4}"
    rf"\s*[:=]?\s*\d[\d.,]*\s*(?:{currencies}))",
    re.IGNORECASE,
)
_plain_words = set(
    "size cỡ màu giá mẫu xe bản tori ai vnd the this that shop bike frame khung theo trong"  # noqa: SIM905
    " việt nam vietnam stripe paypal vnpay momo zalo email"
    " monday tuesday wednesday thursday friday saturday sunday"
    " january february march april june july august september october november december"
    " christmas tết noel".split()
)
_unknown_name = re.compile(
    r"(?<![\w.-])[A-Z][\w'’-]*(?:\s+(?:[A-Z][\w'’.-]*|\d[\w.-]*))+"
    r"|(?<=[\w,] )[A-Z][a-z]{3,}(?![\w-])"
    r"|(?<![\w.-])[A-Z][a-z]{3,}(?=\s+(?:giá|costs?)\b)"
)
# "Escape Disc 3" when the shop only has the Escape Disc 2.
_other_number = re.compile(
    r"\s+(\d{1,2})(?=\s+(?:giá|còn|hết|có|đang|costs?|is|has|are)\b|\s+[A-Z][a-z]"
    r"|\s*(?:[:;!?(]|[.,](?!\d)|$))"
)


def _name_runs(name: str) -> Iterator[str]:
    """Every run of words of a product name that can stand for the product."""
    words = name.split()
    makers = [
        at
        for at, word in enumerate(words)
        if at and re.fullmatch(part_makers, word, re.IGNORECASE)
    ]
    for start in range(len(words)):
        # "Shimano 105 Di2" is a part, also of the bike that is named after it.
        if words[start] == "-" or (makers and start >= makers[0]):
            continue
        for end in range(start + 1, len(words) + 1):
            run = " ".join(words[start:end]).strip(' -"').casefold()
            if end - start == 1 and (
                run in generic
                or run == words[0].casefold()
                # "PD-R550" is a name of its own, "FX" and "C" are none.
                or not re.match(r"[^\W\d]{4}|(?=.*\d{3})[\w-]{6}", run)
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
    options: str = ""


@dataclass
class Record:
    name: str
    kind: str = ""
    category: str = ""
    grams: int | None = None  # The lightest of its variants, for the delivery fee.
    recorded: float | None = None  # What its maker says that it weighs.
    prices: set[int] = field(default_factory=set)
    available: int | None = None
    items: list[Item] = field(default_factory=list)
    told: str = ""
    delivery: bool | None = None  # False: only to be picked up at a store.

    @property
    def complete(self) -> bool:
        """A list of 16 may have been cut off there: it proves no sum and no gap."""
        return len(self.items) != 16

    @property
    def weight(self) -> float | None:
        return self.recorded or self.grams

    @property
    def sizes(self) -> set[str]:
        return {size for item in self.items for size in item.sizes}


def measured(match: re.Match[str]) -> tuple[str, list[tuple[float, float]]]:
    """The unit of a measure, and each figure with how far it may have been rounded."""
    first, second, *units = match.groups()
    unit, scale = next(key for key, used in zip(_measures, units, strict=True) if used)
    figures = [one.replace(",", ".") for one in (first, second) if one]
    return unit, [
        (float(one) * scale, 0.51 * scale / 10 ** len(one.partition(".")[2]))
        for one in figures
    ]


@dataclass(frozen=True)
class Mention:
    start: int
    end: int
    slugs: frozenset[str]


@dataclass(frozen=True)
class Difference:
    """ "A costs more than B": 1 for more, -1 for less, 0 when it does not say which."""

    sign: int
    start: int
    end: int
    first: set[str]
    second: set[str]


Group = list[Record]  # The products that one name can stand for.
# Where a part of a sentence starts, and the products that it is about.
Parts = list[tuple[int, list[frozenset[str]]]]


@dataclass
class Grounding(Rules):
    """The records read in this turn. Nothing from an earlier answer counts."""

    products: dict[str, Record] = field(default_factory=dict)
    catalogue: dict[str, str] = field(default_factory=dict)
    skus: dict[str, str] = field(default_factory=dict)
    stores: dict[tuple[str, str], int] = field(default_factory=dict)
    fitting: set[str] = field(default_factory=set)
    charted: set[str] = field(default_factory=set)
    # The sizes that the chart of a model gives for the height of the visitor.
    fits: dict[str, set[str]] = field(default_factory=dict)
    budgets: set[Decimal] = field(default_factory=set)
    cheapest: int | None = None  # Of the goods that the visitor names a budget for.
    # The sums that this answer has named so far: a total adds some of them up.
    stated: list[Decimal] = field(default_factory=list)
    answered: list[str] = field(default_factory=list)  # The products it has named.
    compared: list[str] = field(default_factory=list)  # Those of the question.
    asked: list[str] = field(default_factory=list)  # As named in the newest one.
    talked: list[str] = field(default_factory=list)  # What the talk was about before.
    strange: list[str] = field(default_factory=list)  # Asked for, but not sold here.
    latest: list[str] = field(default_factory=list)
    focus: str | None = None

    def hear(self, said: str) -> None:
        self.heard.append(said)
        self.budgets.update(map(Decimal, amounts_in(said)))

    def read(self, facts: JsonValue) -> None:
        latest: list[str] = []
        for entry in facts if isinstance(facts, list) else [facts]:
            if isinstance(entry, dict):
                latest += self._read_entry(entry)
        if latest:
            self.latest = list(dict.fromkeys(latest))
            self.focus = self.latest[0] if len(self.latest) == 1 else None

    def _read_entry(self, entry: dict[str, JsonValue]) -> list[str]:
        match entry:
            case {"slug": str(slug), "name": str(name)}:
                record = self.products.setdefault(slug, Record(name))
                record.told += f" {entry}".casefold()
                record.kind = str(entry.get("kind") or record.kind)
                record.category = str(entry.get("category") or record.category)
                if found := _kilograms.search(str(entry.get("recorded_weight"))):
                    record.recorded = float(found[1]) * 1000
                price, available = entry.get("from_price_vnd"), entry.get("available")
                if isinstance(price, int):
                    record.prices.add(price)
                if isinstance(available, int):
                    record.available = available
                if isinstance(delivery := entry.get("delivery"), bool):
                    record.delivery = delivery
                variants = entry.get("variants")
                for one in variants if isinstance(variants, list) else []:
                    grams = one.get("weight_grams") if isinstance(one, dict) else None
                    if isinstance(grams, int):
                        record.grams = min(grams, record.grams or grams)
                if isinstance(variants, list) and len(variants) >= len(record.items):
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
            case {"state": str(), "payment_due_on": _}:
                self.orders = True
            case {"sku": str(sku), "unit_vnd": int()}:
                return [self.skus[sku]] if sku in self.skus else []
            case {
                "chart": {"name": str(name), "ranges": list(ranges)},
                "matches": list(matches),
            }:
                # "Giant Escape Disc 2 (2025)" is the chart of the Giant Escape Disc 2.
                fits = self.fits.setdefault(name.partition(" (")[0].casefold(), set())
                known_sizes = ((ranges, self.charted), (matches, self.fitting))
                for rows, known in (*known_sizes, (matches, fits)):
                    for row in rows:
                        if isinstance(row, dict):
                            known |= sizes_in(str(row.get("size")))
                for size in cast_list(entry.get("borderline_sizes")):
                    self.fitting |= sizes_in(str(size))
                    fits |= sizes_in(str(size))
        return []

    def _item(self, slug: str, record: Record, variant: dict[str, JsonValue]) -> Item:
        sku, options = str(variant.get("sku")), variant.get("options")
        price, available = variant.get("price_vnd"), variant.get("available")
        options = options if isinstance(options, dict) else {}
        size = str(options.get("size") or "")
        self.skus[sku] = slug
        stores = variant.get("available_by_store")
        for store, count in (stores if isinstance(stores, dict) else {}).items():
            if isinstance(count, int):
                self.stores[sku, store] = count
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
            " ".join(map(str, options.values())).casefold(),
        )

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

    def named(self, text: str) -> list[str]:
        """The products that a text calls by a name of their own, in its order."""
        slugs = [mention.slugs for mention in self._mentions(text)]
        return list(dict.fromkeys(next(iter(one)) for one in slugs if len(one) == 1))

    def sources(self, answer: list[str]) -> list[str]:
        return list(
            dict.fromkeys(
                self.products[slug].name
                for sentence in answer
                if self._claims(clear_amounts(in_digits(sentence)))
                for slug in self.named(sentence)
            )
        )

    def unbacked(self, sentence: str) -> Kind | None:
        """What the sentence states that no record of this turn backs."""
        if len(sentence) > 1000:  # An answer has at most 80 words.
            return "length"
        if self.strange and _bare_yes.match(sentence) and not negated.search(sentence):
            return "product"
        return self._unbacked(sentence) or self._agreed(sentence)

    def _agreed(self, sentence: str) -> Kind | None:
        """What is wrong with the question that a bare "yes, you can" agrees to."""
        yes = _bare_yes.match(sentence)
        if (
            yes is None
            or not self.heard
            or negated.search(sentence)
            or len(sentence[yes.end() :].split()) > 6  # Says itself what it means.
        ):
            return None
        said = _asking.sub("", self.heard[0].rstrip(" .?!"))
        agreeing = copy(self)
        agreeing.heard = ["", *self.heard]
        return agreeing._unbacked(re.split(r"[.?!\n]", said)[-1].strip())

    def _unbacked(self, sentence: str) -> Kind | None:
        text = clear_amounts(sentence.translate(str.maketrans("", "", "*_`~")))
        text = in_digits(text)
        if kind := self.broken(text):
            return kind
        for denied in _denied.finditer(text):
            name = denied["name"].rstrip(".").casefold()
            if name not in self._names() and name not in self._brands():
                text = _blank(text, denied.start("name"), denied.end("name"))
            elif denied["whole"] is not None:
                return "product"
        products = self._mentions(text)
        mentions = [*products, *self._makers(text, products)]
        mentions += self._kinds(text, mentions)
        mentions.sort(key=lambda one: one.start)
        parts, seconds = self._parts_of(text, mentions)
        for mention in mentions:
            number = _other_number.match(text, mention.end)
            if number and not any(
                re.search(rf"\b{number[1]}\b", self._called(slug))
                for slug in mention.slugs
            ):
                return "product"
            text = _blank(text, mention.start, mention.end)
        fallback = self.focus or (
            next(iter(self.products)) if len(self.products) == 1 else None
        )
        if not parts:
            subject = None if _other.search(text) else fallback
            count = next((n for n, words in _several.items() if words.search(text)), 0)
            both = self.answered[-count:] if self.answered else self.compared[:count]
            if 0 < count <= len(both):
                parts = [(0, [frozenset({slug}) for slug in both])]
            else:
                wanted = frozenset({subject}) if subject else self._wanted(text)
                parts = [(0, [wanted] if wanted else [])]
        asked = text.rstrip().endswith("?")
        differences = self._differences(text, mentions, seconds)
        if mentions and not (
            asked
            or _condition.search(claimed := _wish.sub("", text))
            or _no_claim.search(claimed)
        ):
            if not all(self._in_order(text, one) for one in differences):
                return "price"
            heavier = self._differences(text, mentions, seconds, _weights)
            if not all(self._weighed_in_order(text, one) for one in heavier):
                return "measure"
            if kind := self._not_first(text, parts):
                return kind
        if not asked and not self._measures_hold(text, mentions, parts):
            return "measure"
        if self._more_than_cost_less(text):
            return "product"
        if not asked and _range.search(text) and not _at_most.search(text):
            return "measure"
        sums = [*self.stated, *map(Decimal, amounts_in(text))]
        together = [one.slugs for one in products] or [
            frozenset({slug}) for slug in self.asked
        ]
        values: list[Span | None] = []
        unmarked = text
        for match in money.finditer(unmarked):
            part = max(
                i for i, (start, _) in enumerate(parts) if start <= match.start()
            )
            subjects = {slug for slugs in parts[part][1] for slug in slugs}
            mark = " "
            if (
                not self._is_fee(unmarked, match, subjects, mentions)
                and not self._budget(unmarked, match, subjects)
                and not self._total(unmarked, match, sums, subjects, together)
                and not self._differs(unmarked, match, differences)
                and not self._beside_budget(unmarked, amount(match), subjects)
                and not (
                    _price_of_the_other.search(unmarked[: match.start()])
                    and amount(match) in self._prices(self._others(subjects))
                )
            ):
                mark = chr(0xE000 + len(values))
                values.append(span(unmarked, match))
            text = _blank(text, match.start(), match.end(), mark)
        if _ungrounded_amount.search(without_refused(text)):
            return "price"
        ends = [*(start for start, _ in parts[1:]), len(text)]
        kinds = [
            self._part(text[start:end], named, values, asked, bool(mentions))
            for (start, named), end in zip(parts, ends, strict=True)
        ]
        if firsts := {one.slugs for one in products if one not in seconds}:
            (only, *others) = firsts
            self.focus = next(iter(only)) if not others and len(only) == 1 else None
        kind = next((kind for kind in kinds if kind), None)
        if kind is None:
            self.stated = sums
            told = [next(iter(one.slugs)) for one in products if len(one.slugs) == 1]
            kept = [slug for slug in self.answered if slug not in told]
            self.answered = [*kept, *dict.fromkeys(told)]
        return kind

    def _wanted(self, text: str) -> frozenset[str]:
        """The goods of the newest question, for a sentence that names none."""
        if _other.search(text):
            return frozenset()
        # "White helmets in M" names them itself. "A bike with wide tyres" does not.
        subject = " ".join(text.split()[:3])
        types = kinds_in(subject) or kinds_in("".join(self.heard[:1]))
        kind = {
            slug
            for slug, one in self.products.items()
            if types and f"{one.kind}/{one.category}".startswith(types)
        }
        return frozenset(kind & set(self.asked) or kind or self.asked)

    def _is_fee(
        self,
        text: str,
        match: re.Match[str],
        subjects: set[str],
        mentions: list[Mention],
    ) -> bool:
        """Whether a sum is what a service or the delivery costs, and no price."""
        before = re.split(r"[;:()]|,(?!\d)", text[: match.start()])[-1]
        after = re.split(r"[;:()]|,(?!\d)", text[match.end() :])[0]
        # Without a product, the question or a service tells what the sum is for.
        of_fees = self._rows(text) or (
            not as_price.search(before)
            and any(map(fee_words.search, [text, *self.heard[:1]]))
        )
        if (mentions or not of_fees) and not (
            fee_words.search(before)
            or (fee_words.search(after) and not as_price.search(before))
        ):
            return False
        of_one = mentions or _this_one.search(text)
        grams = self._lightest(subjects if of_one else set(), before)
        return amount(match) in self.fees(
            text, before + after, grams, goods=bool(mentions)
        )

    def _lightest(self, subjects: set[str], text: str) -> int:
        """What the parcel weighs at least, for a bike never costs the lowest fee."""
        if not subjects and sent_bike.search(text):
            subjects = {s for s, one in self.products.items() if one.kind == "bike"}
        known = (self.products[slug].grams for slug in subjects & self.products.keys())
        return min(filter(None, known), default=0)

    def _parts_of(
        self, text: str, mentions: list[Mention]
    ) -> tuple[Parts, list[Mention]]:
        """Where a sentence starts to be about which products, and those after "than"."""
        groups: list[list[Mention]] = []
        seconds: list[Mention] = []
        for index, mention in enumerate(mentions):
            before = text[mentions[index - 1].end if index else 0 : mention.start]
            if groups and _joined.fullmatch(before):
                groups[-1].append(mention)
            else:
                groups.append([mention])
                if _than.search(before):
                    seconds.append(mention)
        parts: Parts = []
        for index, group in enumerate(groups):
            parts.append((group[0].start if index else 0, [one.slugs for one in group]))
            if group[0] in seconds:
                first = (
                    [one.slugs for one in groups[index - 1]]
                    if index
                    else [frozenset(self._others(set(group[0].slugs)))]
                )
                rest = [*groups[index + 1 : index + 2]]
                end = rest[0][0].start if rest else len(text)
                back = _goes_back.match(text, group[-1].end, end)
                if back and all(first):
                    parts.append((back.end(), first))
        return parts, seconds

    def _others(self, slugs: set[str]) -> set[str]:
        """What these are compared with: the rest of the question, or what came before."""
        if slugs & set(self.compared):
            return set(self.compared) - slugs
        before = [one for one in self.answered if one not in slugs][-1:]
        return set(before) or {*self.asked, *self.talked} - slugs

    def _prices(self, slugs: set[str]) -> set[int]:
        known = slugs & self.products.keys()
        return {price for slug in known for price in self.products[slug].prices}

    def _differences(
        self,
        text: str,
        mentions: list[Mention],
        seconds: list[Mention],
        comparisons: dict[int, re.Pattern[str]] = _costs,
    ) -> list[Difference]:
        firsts = [one for one in mentions if one not in seconds]
        found = []
        for sign, words in comparisons.items():
            for match in words.finditer(text):
                before = [one for one in firsts if one.start < match.end()]
                if named := before[-1:] or firsts[:1]:
                    first = set(named[0].slugs)
                elif seconds:
                    first = self._others(set(seconds[0].slugs))
                else:
                    first = set(filter(None, [self.focus])) or set(self.compared[:1])
                after = [one for one in seconds if one.start >= match.start()]
                if named := after[:1] or seconds[-1:]:
                    second = set(named[0].slugs)
                elif len(firsts) > 1:
                    second = {slug for one in firsts for slug in one.slugs} - first
                else:
                    second = self._others(first)
                found.append(
                    Difference(sign, match.start(), match.end(), first, second)
                )
        return found

    def _in_order(self, text: str, said: Difference) -> bool:
        """Whether the one that is said to cost more does. A sum next to it is another check."""
        first, second = self._prices(said.first), self._prices(said.second)
        if (
            not (said.sign and first and second)
            or _own_limit.match(text, _end(_by, text, said.end))
            or _not_these.search(re.split(r"[;:,(]", text[: said.end])[-1])
        ):
            return True
        return any(
            said.sign * (one - other) > 0 for one, other in product(first, second)
        )

    def _weighed_in_order(self, text: str, said: Difference) -> bool:
        """Whether the one that is said to be heavier is, by what is recorded of both."""
        if (
            not (said.first and said.second)
            or said.first & said.second
            or _not_these.search(re.split(r"[;:,(]", text[: said.end])[-1])
        ):
            return True
        first, second = (
            [self.products[slug].weight for slug in slugs & self.products.keys()]
            for slugs in (said.first, said.second)
        )
        return any(
            said.sign * (one - other) > 0
            for one, other in product(first, second)
            if one and other
        )

    def _not_first(self, text: str, parts: Parts) -> Kind | None:
        """What is wrong with "the cheapest": it is not, in any group that is spoken of."""
        named = {slug for _, groups in parts for slugs in groups for slug in slugs}
        this = self.products.get(min(named, default=""))
        found = _superlative.search(text)
        if this is None or len(named) != 1 or found is None:
            return None
        clause = next(one for one in clauses.split(text) if _superlative.search(one))
        for words in (_whole_shop, _superlative, _told_value):
            clause = words.sub(" ", clause)
        if _among.search(clause):
            return None  # The cheapest with hydraulic brakes, or under 20 million.
        like = [one for one in self.products.values() if one.kind == this.kind]
        grown = [one for one in like if one.category != "kids"]
        groups = [like, grown] if this in grown else [like]
        spoken = " ".join([text, *self.heard])
        if _category.search(text):
            groups.append([one for one in like if one.category == this.category])
        if not _whole_shop.search(text):
            maker = this.name.split(" ")[0]
            if _category.search(spoken):
                groups.append([one for one in like if one.category == this.category])
            if re.search(rf"\b{re.escape(maker)}\b", spoken, re.IGNORECASE):
                groups.append([one for one in like if one.name.startswith(maker)])
        by_weight = bool(_weight_words.search(found[0]))

        def size(one: Record) -> float:
            return (one.weight if by_weight else min(one.prices, default=0)) or 0

        for group in groups:
            sizes = [size(one) for one in group if size(one)]
            extreme = max if _highest.search(found[0]) else min
            if sizes and size(this) == extreme(sizes):
                return None
        return "measure" if by_weight else "price"

    def _differs(
        self, text: str, match: re.Match[str], differences: list[Difference]
    ) -> bool:
        """Whether a sum is what one costs more than the other, next to words that say so."""
        value = span(text, match)
        return value is not None and any(
            value[0] <= more <= value[1]
            for said in differences
            if (
                _end(_by, text, said.end) == match.start()
                if said.end <= match.start()
                else not text[match.end() : said.start].strip()
            )
            for one in self._prices(said.first)
            for other in self._prices(said.second)
            for more in (
                {said.sign * (one - other)} if said.sign else {one - other, other - one}
            )
        )

    def _total(
        self,
        text: str,
        match: re.Match[str],
        sums: list[Decimal],
        subjects: set[str],
        together: list[frozenset[str]],
    ) -> bool:
        """Whether a sum is some of the others added up, or one of them several times."""
        value, near = amount(match), span(text, match)
        if near is None:
            return False
        others = [one for one in dict.fromkeys(sums) if one != value][-8:]
        prices = [
            Decimal(price)
            for slug in subjects & self.products.keys()
            for price in self.products[slug].prices
        ]
        totals: list[Decimal | int] = [
            sum(some) for size in (2, 3, 4) for some in combinations(others, size)
        ]
        singles = [*others, *prices]
        totals += [count * one for count in self._counts(text) for one in singles]
        if len(together) > 1:  # "Both together are ...", without the price of each.
            each = [self._prices(set(slugs)) for slugs in together[:4]]
            totals += [sum(some) for some in product(*each)]
        if sending.search(text):  # Goods and what it costs to send them.
            grams = self._lightest(subjects, text)
            fees = self.fees(text, text, grams, goods=True)
            totals += [one + fee for one in [*totals, *singles] for fee in fees]
        return any(near[0] <= one <= near[1] for one in totals)

    def _counts(self, text: str) -> set[int]:
        """How many of something the sentence or the question speaks of: two or more."""
        said = _so_many.finditer(" ; ".join([text, *self.heard[:1]]))
        found = (match[1].casefold() for match in said)
        return {counted.get(one) or int(one) for one in found} - {0, 1}

    def _budget(self, text: str, match: re.Match[str], subjects: set[str]) -> bool:
        """The visitor's own amount passes as a limit, never as a price or a discount."""
        value = amount(match)
        opening = re.split(r"[;:]|,(?!\d)", text[: match.start()])[-1]
        rest = re.split(r"[;:]|,(?!\d)", text[match.end() :])[0]
        before = text[: match.start()]
        none = _none_before.search(before) if not rest.strip(" .!") else None
        if re.search(_under, before, re.IGNORECASE):
            none = none or _none_after.match(text, match.end())
        if none and value is not None:  # "No helmet under 1 million": the prices tell.
            return self._least(none[1] or none[2]) > value
        if value not in self.budgets or _reduction.search(text):
            return False
        if re.search(
            r"\b(?:không phải|chứ không|not)\s+(?:là |giá )?$", before, re.IGNORECASE
        ):
            return True  # "It is 19.9 million, not 17": theirs was wrong.
        priced = as_price.search(opening) or _name_gap.search(opening)
        if _nothing_found.search(opening) or (
            _nothing_found.search(rest) and not priced
        ):
            return True
        if _money_first.fullmatch(opening) and _goes_on.match(text, match.end()):
            return True
        words = list(_limit.finditer(before[-24:]))
        if not words:
            return False
        if words[-1]["budget"]:
            return True
        # "Under 10 million" is a claim about a product: a price read this turn must agree.
        return any(
            price <= value if words[-1]["under"] else price >= value
            for slug in subjects or self.products
            if slug in self.products
            for price in self.products[slug].prices
        )

    def _beside_budget(
        self, text: str, value: Decimal | None, subjects: set[str]
    ) -> bool:
        """Whether it is what a price leaves of the budget, or takes beyond it."""
        left, over = _left_of_it.search(text), _beyond_it.search(text)
        return any(
            (left and value == budget - price) or (over and value == price - budget)
            for budget in self.budgets
            for price in self._prices(subjects)
        )

    def _least(self, noun: str) -> float:
        """The lowest price of what "no helmet", "no bike" or "no product" is about."""
        anything = _anything.fullmatch(noun)
        if not (anything or _bikes.fullmatch(noun)):
            return self.cheapest or inf
        records = self.products.values()
        prices = (
            min(one.prices, default=inf)
            for one in records
            if anything or one.kind == "bike"
        )
        return min(prices, default=inf)

    def _part(
        self,
        text: str,
        named: list[frozenset[str]],
        values: list[Span | None],
        asked: bool,
        mentioned: bool,
    ) -> Kind | None:
        # "Giant Recon" can be either of two lights: one that bears the claim out is enough.
        records = [
            [self.products[slug] for slug in sorted(slugs & self.products.keys())]
            for slugs in named
        ]
        unread = not all(records)
        if unread:
            records = []
        if not asked and not self._parts_hold(text, records):
            return "parts"
        # "Both have a carbon frame" is told of each, other things of one of them.
        told_of = records if _each_one.search(text) else [list(chain(*records))]
        if not asked and not all(
            specs_hold(text, " ".join(one.told for one in some), alone=len(some) == 1)
            for some in told_of
        ):
            return "parts"
        if not asked and (wrong := self._too_many(text, records)):
            return wrong
        text = _fitted.sub(" ", text)
        sizes: set[str] = set()
        for clause in clauses.split(_list_comma.sub(" / ", text)):
            told = sizes_in(clause)
            sizes = told or sizes
            kind: Kind | None = None
            if re.search("[\ue000-\uf8ff]", clause) and not (
                records
                and all(
                    any(
                        self._price_holds(
                            clause, one, sizes, values[ord(mark) - 0xE000]
                        )
                        for one in group
                    )
                    for mark in re.findall("[\ue000-\uf8ff]", clause)
                    for group in records
                )
            ):
                kind = "price"
            elif not self._counts_hold(clause, records, sizes):
                kind = "stock"
            elif not asked and not _condition.search(clause):
                if not self._stock_holds(clause, records, sizes, mentioned):
                    kind = "stock"
                elif (
                    told := sizes_in(_not_advised.sub("", clause))
                ) and not self._sizes_hold(clause, records, told):
                    kind = "size"
                elif not self._delivery_holds(clause, records):
                    kind = "delivery"
                elif not self._colours_hold(clause, records):
                    kind = "colour"
            if kind and unread:
                return "product"
            if kind:
                return kind
            if self._claims(clause) and self._stranger(text, records):
                return "product"
        return None

    def _brands(self) -> dict[str, set[str]]:
        brands: dict[str, set[str]] = {}
        for slug, record in self.products.items():
            brands.setdefault(record.name.split(" ")[0].casefold(), set()).add(slug)
        return brands

    def _makers(self, text: str, products: list[Mention]) -> list[Mention]:
        """A maker without a model: its goods that the answer has named, or any of them."""
        made = every = self._brands()
        named = {one.slugs for one in products}
        # "The Trek FX 2 is a hybrid of Trek" goes on about the FX 2.
        for one in products:
            text = _blank(text, one.start, one.end)
            made = {
                name: slugs for name, slugs in made.items() if not slugs & one.slugs
            }
        # Next to another product, "the Trek" is the one that was named before.
        alone = len(named) > 1 and not _all_of_them.search(text)
        for name, slugs in every.items() if alone else ():
            if len(own := [one for one in named if one & slugs]) == 1:
                made[name] = set(own[0])
        return [
            Mention(found.start(), found.end(), meant)
            for name, slugs in made.items()
            for found in re.finditer(
                # "Trek 5" may be a model of its own, "Trek 5.110.000 VND" is a sum.
                rf"(?<![\w-]){re.escape(name)}(?![\w-]|\s+(?-i:[A-Z]|\d+(?![\d.,]*\d|\s*(?:{currencies}))))",
                text,
                re.IGNORECASE,
            )
            if found[0][0].isupper()
            # "It has Shimano gears" is about its parts, not about the goods of Shimano.
            and not (
                re.fullmatch(part_makers, name) and _uses.search(text[: found.start()])
            )
            # "Every Trek" has to be true of each, "a Trek" of one.
            for meant in (
                [frozenset({slug}) for slug in sorted(slugs)]
                if _every_one.search(text[: found.start()])
                else [frozenset(slugs & set(self.answered) or slugs)]
            )
        ]

    def _kinds(self, text: str, mentions: list[Mention]) -> list[Mention]:
        """ "The lock is 490k": those of the talk, or any lock of the shop."""
        for one in mentions:  # "The lamp Giant Combo, 510k": the sum is of that one.
            text = _blank(text, one.start, one.end, ";")
        talk = {*self.asked, *self.compared, *self.answered}
        found = []
        for match in _kind_before_sum.finditer(text):
            types = tuple(
                kind
                for kind, words in kinds.items()
                if re.fullmatch(words, match[0], re.IGNORECASE)
            )
            slugs = {
                slug
                for slug, one in self.products.items()
                if f"{one.kind}/{one.category}".startswith(types or "bike/")
            }
            named = slugs & talk or (slugs if types else slugs & {self.focus})
            if named:
                found.append(Mention(match.start(), match.end(), frozenset(named)))
        return found

    def _delivery_holds(self, clause: str, records: list[Group]) -> bool:
        pickup = bool(_pickup_only.search(clause))
        if name := _name_gap.search(clause):  # "Giao xe Escape về Cần Thơ được"
            clause = f"{clause[: name.start()]} {clause[name.end() :]}"
        if (
            (name or _this_one.search(clause))
            and _sent_somewhere.search(clause)
            and not negated.search(clause)
        ):
            clause += " giao tận nơi"
        several = len(records) > 1 and any(
            one.search(clause) for one in _several.values()
        )
        if not (pickup or _delivered.search(clause)) or (
            _other_goods.search(clause) and not several
        ):
            return True
        return all(
            any(record.delivery in (None, not pickup) for record in group)
            for group in records
        )

    def _too_many(self, text: str, records: list[Group]) -> Kind | None:
        """Which number of colours, sizes or models is more than there are."""
        items = [item for group in records for one in group for item in one.items]
        colours = {item.finish for item in items if item.finish}
        sizes = {item.sizes for item in items if item.sizes}
        models = Counter(one.kind for one in self.products.values())
        limits: list[tuple[str, int, Kind]] = [
            ("colour", len(colours), "colour"),
            ("size", len(sizes), "size"),
            ("bike", models["bike"], "product"),
            ("helmet", models["helmet"], "product"),
        ]
        for match in _how_many.finditer(text):
            number = counted.get(match["number"].casefold()) or int(match["number"])
            for name, limit, kind in limits:
                if match[name] and 0 < limit < number:
                    return kind
        return None

    def _more_than_cost_less(self, text: str) -> bool:
        """Whether there are fewer bikes or helmets below a price than the text says."""
        for match in _how_many.finditer(text):
            kind = "bike" if match["bike"] else "helmet" if match["helmet"] else None
            below = _below.match(text, match.end())
            if kind is None or below is None:
                continue
            number = counted.get(match["number"].casefold()) or int(match["number"])
            (most,) = amounts_in(below[0])[:1] or [0]
            cheap = [
                one
                for one in self.products.values()
                if one.kind == kind and any(price <= most for price in one.prices)
            ]
            if 0 < len(cheap) < number:
                return True
        return False

    def _parts_hold(self, text: str, records: list[Group]) -> bool:
        """Whether a rack that "comes with" a bike is recorded, and not only its mounts."""
        for claim in _fitted.finditer(text):
            fitted = claim["parts"] or claim["between"]
            if _place_for_it.search(fitted) or _no_claim.search(text[: claim.start()]):
                continue
            absent = bool(_absent.search(text[: claim.start()][-12:]))
            for words, recorded in _parts.items():
                if re.search(rf"\b(?:{words})\b", fitted, re.IGNORECASE) and any(
                    all(
                        absent
                        == bool(
                            re.search(rf"{recorded}(?![^,;|]*\bmount)", record.told)
                        )
                        for record in group
                    )
                    for group in records
                ):
                    return False
        return True

    def _measures_hold(self, text: str, mentions: list[Mention], parts: Parts) -> bool:
        """Whether a weight or another measure is recorded of its product, rounded at most."""
        about = {slug for _, named in parts for slugs in named for slug in slugs}
        if about and (mentions or _it.search(text)):
            records = [
                self.products[slug].told for slug in about & self.products.keys()
            ]
            written = " ".join([*records, *self.documents])
            # "battery_life_hours_max: 20" has its unit in front.
            written += "".join(f" {n} hours" for n in _hours_first.findall(written))
            proof = "".join(_proof.findall(text)).replace(" ", "")  # "IP67"
            if proof.casefold() not in written.casefold():
                return False
            if _powered.search(text) and not _every_so_often.search(text):
                # How long a battery charges or lasts.
                times = {one for one in quantities(text) if one[1] == "minutes"}
                if times - quantities(written):
                    return False
        for match in _measure.finditer(text):
            *_, named = (named for start, named in parts if start <= match.start())
            owners = {slug for slugs in named for slug in slugs}
            unit, figures = measured(match)
            if not owners or (
                unit in {"mm", "km", "age"}
                and not mentions
                and not _reaches.search(text)
            ):
                continue  # Advice, such as to oil a chain every 200 km.
            before = text[: match.start()]
            for one in mentions:  # "500 Wh of the Canyon", "the 11.8 kg Trek"
                if re.fullmatch(r"[^,.;:]{1,8}", text[match.end() : one.start]):
                    owners |= one.slugs
            if than := _more_or_less.search(before) or _price_of_the_other.search(
                before
            ):
                owners |= self._others(owners) | {
                    s for one in mentions for s in one.slugs
                }
            told = [self.products[slug].told for slug in owners & self.products.keys()]
            told += self.documents
            # "Yes, it weighs 9 kg" only agrees with the visitor.
            part = clauses.split(before)[-1]
            if (
                unit == "mm"
                or not _it.search(part)
                or _yours.search(part)
                or negated.search(part)
            ):
                told += self.heard
            known = [
                size
                for found in _measure.finditer(" ".join(told))
                for kind, sizes in [measured(found)]
                for size, _ in sizes
                if kind == unit
            ]
            if unit == "mm":  # Records name them without a unit, too.
                known += map(float, re.findall(r"\d+(?:\.\d+)?", " ".join(told)))
            if unit == "g":
                known += [
                    count * one for count in self._counts(text) for one in known[:9]
                ]
            if than:
                known += [abs(one - other) for one, other in combinations(known, 2)]
            loose = 0.03 if rounded.search(before) else 0
            if not all(
                any(abs(size - one) <= max(near, loose * size) for one in known)
                for size, near in figures
            ):
                return False
        return True

    def _colours_hold(self, clause: str, records: list[Group]) -> bool:
        # "If you like grey, there is one" is a claim, "do you like grey" is none.
        if _no_claim.search(clause) and not re.search(r"\bthì (?:có|còn)\b", clause):
            return True
        absent = bool(_absent.search(clause))
        return all(
            any(
                any(finish.search(item.options) for item in record.items) != absent
                or (_dress.search(clause) and record.kind != "wear")
                for record in group
            )
            for finish in _colours_in(clause)
            for group in records
        )

    def _alone(self, clause: str, records: list[Group], sizes: set[str]) -> bool:
        """Whether "only in Hanoi", "only in black" or "only size S" leaves nothing else."""
        only = _only.search(clause)
        if only is None or _count.search(clause):
            return True
        rest = clause[only.end() :]
        if not (_stores_in(rest) or _colours_in(rest) or sizes_in(rest)):
            rest = clause[: only.start()]  # "It comes in S and M only."
        stores, finishes, told = _stores_in(rest), _colours_in(rest), sizes_in(rest)

        def alone(record: Record) -> bool:
            names = {item.finish for item in self._chosen(record, rest, set())}
            named = len(names) < len({item.finish for item in record.items})
            for item in record.items:
                if named or finishes:
                    other = item.finish not in names and (
                        not sizes or told or sizes & item.sizes
                    )
                else:
                    other = bool(told) and not told & item.sizes
                if other and item.available:
                    return False
            return not stores or not any(
                left and store not in stores and self.skus[sku] in self.products
                for (sku, store), left in self.stores.items()
                if self.products.get(self.skus[sku]) is record
            )

        return all(any(map(alone, group)) for group in records)

    def _claims(self, clause: str) -> bool:
        return bool(
            re.search("[\ue000-\uf8ff]", clause)
            or _in_stock.search(clause)
            or (_stock_words.search(clause) and _count.search(clause))
        )

    def _stranger(self, text: str, records: list[Group]) -> bool:
        """A name that is in no record: the price beside it is not that product's."""
        for store in stores.values():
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
            name = " ".join(words).casefold()
            if any(name in document.casefold() for document in self.documents):
                continue  # A province, a service or a step of the checkout.
            finish = re.sub(r"\s+\d+$", "", name)
            if any(
                finish == item.finish
                for group in records
                for one in group
                for item in one.items
            ):
                continue  # "Lava 2": how many there are of a colour.
            if not any(
                name in record.told
                or (opens and len(words) > 1 and name.partition(" ")[2] in record.told)
                for group in records
                for record in group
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
        finishes |= {
            item.finish
            for colour in _colours_in(said)
            for item in record.items
            if colour.search(item.finish)
            and not any(colour.search(finish) for finish in finishes)
        }
        return [
            item
            for item in record.items
            if (not sizes or sizes & item.sizes)
            and (not finishes or item.finish in finishes)
        ]

    def _price_holds(
        self, clause: str, record: Record, sizes: set[str], said: Span | None
    ) -> bool:
        chosen = self._chosen(record, clause, sizes)
        prices = (
            {item.price for item in chosen}
            if 0 < len(chosen) < len(record.items)
            else record.prices
        )
        return said is not None and any(
            price is not None and said[0] <= price <= said[1] for price in prices
        )

    def _asked_left(
        self, record: Record, clause: str, sizes: set[str], stores: set[str]
    ) -> int | None:
        """As _left, by the options of the newest question where the clause has none."""
        if len(self._chosen(record, clause, sizes)) < len(record.items):
            return None
        newest = self.heard[0] if self.heard else ""
        return self._left(record, newest, sizes_in(newest), stores)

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
            counts = [
                self.stores[item.sku, store]
                for item in chosen
                for store in stores
                if (item.sku, store) in self.stores
            ]
            return sum(counts) if counts else None
        if len(chosen) == len(record.items):
            return record.available
        seen = sum(item.available for item in chosen)
        return seen if record.complete or (seen and not exact) else None

    def _of_each(
        self, record: Record, clause: str, sizes: set[str], stores: set[str]
    ) -> set[int]:
        """How many there are of each variant, of each size and of each colour."""
        chosen = self._chosen(record, clause, sizes)
        same: set[int] = set()
        keys = [key for key, words in _of_every.items() if words.search(clause)]
        for key in keys if len(keys) == 1 else ("sku", "sizes", "finish"):
            counts: dict[object, int] = defaultdict(int)
            for item in chosen:
                held = [self.stores.get((item.sku, store), 0) for store in stores]
                counts[getattr(item, key)] += sum(held) if stores else item.available
            if len(set(counts.values())) == 1:
                same |= {*counts.values()}
        return same

    def _counts_hold(self, clause: str, records: list[Group], sizes: set[str]) -> bool:
        clause = _numbered_size.sub(" ", clause)
        if not _stores_in(clause) and not _stock_words.search(clause):
            # "2 chiếc Trek" tells how many models there are.
            single = records and all(len(group) == 1 for group in records)
            if not (single and _owned.search(clause) and _name_gap.search(clause)):
                return True
        each = _each.search(clause)
        for piece in _by_store(clause):
            stores = _stores_in(piece)
            # "2 at each of our stores" is told of every one, not of their sum.
            readings = [[stores]]
            options = any(words.search(clause) for words in _of_every.values())
            if (
                each
                and not re.search(r"mỗi (?:một|1)\b", clause)
                and (stores or not options or _each_store.search(clause))
            ):
                every = {store for _, store in self.stores}
                readings.append([{one} for one in stores or every])
                if not options:
                    readings = readings[1:]
            for match in _count.finditer(piece):
                said = next(value for value in match.groups() if value).casefold()
                count = counted.get(said) or int(said)
                if not records or not all(
                    any(
                        all(
                            count
                            in (
                                self._left(one, clause, sizes, store),
                                self._asked_left(one, clause, sizes, store),
                            )
                            or (
                                each
                                and count in self._of_each(one, clause, sizes, store)
                            )
                            for store in apart
                        )
                        for one in group
                        for apart in readings
                        if apart
                    )
                    for group in records
                ):
                    return False
        return True

    def _sizes_hold(self, clause: str, records: list[Group], told: set[str]) -> bool:
        if _absent.search(clause):
            return bool(records) and all(
                any(
                    record.items
                    and record.complete
                    and not any(
                        item.available
                        for size in told
                        for item in self._chosen(record, clause, {size})
                    )
                    for record in group
                )
                for group in records
            )
        taken = _taken.search(clause) and not _in_stock.search(clause)
        if _recommended.search(clause) or (self.fits and taken):
            if self._charted(clause, records, told):
                return True
            # Only the chart of the very model says who a size fits.
            if self.fits and all(len(group) == 1 for group in records) and records:
                return all(
                    told <= self.fits.get(group[0].name.casefold(), set())
                    for group in records
                )
            return told <= self.fitting
        if not records:
            return told <= self.fitting | self.charted
        return all(
            any(told <= record.sizes | self.fitting for record in group)
            for group in records
        )

    def _charted(self, clause: str, records: list[Group], told: set[str]) -> bool:
        """Whether "M is for 170-180 cm" stands in the size chart of the model."""
        heights = re.search(r"\b(1\d\d)\s*(?:-|–|đến|to)\s*([12]\d\d)\b", clause)
        if heights is None or len(told) != 1 or not records:
            return False
        line = re.compile(
            rf"\b{re.escape(min(told))}(?: \([^)]*\))? {heights[1]}-{heights[2]}\b"
        )
        charts = [row for document in self.documents for row in rows_in(document)]
        return all(
            any(
                name.startswith(record.name.casefold()) and line.search(terms)
                for record in group
                for name, terms in charts
            )
            for group in records
        )

    def _stock_holds(
        self, clause: str, records: list[Group], sizes: set[str], named: bool
    ) -> bool:
        if records and not self._alone(clause, records, sizes):
            return False
        if _few.search(clause):
            return any(
                0 < (self._left(one, clause, sizes, _stores_in(clause)) or 0) <= 5
                for group in records
                for one in group
            )
        gone = bool(_sold_out.search(clause))
        if not gone and not _in_stock.search(clause):
            return True
        if _none_of_a_group.search(clause):
            if not named:
                return True
            gone = True
        stores = _stores_in(clause)
        if not records:
            if named or sizes or stores:
                return False
            if (
                _nothing_found.search(clause)
                or _seen_there.search(clause)
                or not _goods_word.search(clause)
            ):
                return True
            records = [[self.products[slug]] for slug in self.latest]

        def holds(record: Record) -> bool:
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
            return True

        return bool(records) and all(any(map(holds, group)) for group in records)


def kinds_in(question: str) -> tuple[str, ...]:
    """The kinds of goods that a question names, as kind or kind/category."""
    return tuple(
        kind
        for kind, words in kinds.items()
        if re.search(rf"\b(?:{words})\b", question, re.IGNORECASE)
    )


def _colours_in(text: str) -> list[re.Pattern[str]]:
    """What the finishes of the colours are called that a text names."""
    found = []
    for words, finish in _colours.items():
        text, count = words.subn(" ", text)
        found += [finish] * bool(count)
    return found


def _stores_in(text: str) -> set[str]:
    return {name for name, words in stores.items() if words.search(text)}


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


def cast_list(value: JsonValue) -> Iterator[JsonValue]:
    if isinstance(value, list):
        yield from value


def _end(words: re.Pattern[str], text: str, start: int) -> int:
    match = words.match(text, start)
    return match.end() if match else start


def _blank(text: str, start: int, end: int, mark: str = " ") -> str:
    return text[:start] + mark + " " * (end - start - 1) + text[end:]
