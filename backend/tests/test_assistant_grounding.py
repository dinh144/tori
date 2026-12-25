import pytest
from pydantic import JsonValue
from test_assistant_delivery import CAN_THO, HCMC

from tori.assistant_grounding import Grounding


def product(
    slug: str, name: str, price: int | None, *rows: tuple[str, str, int]
) -> dict[str, JsonValue]:
    variants: list[JsonValue] = [
        {
            "sku": f"TORI-{slug.upper()}-{number}",
            "price_vnd": price,
            "options": {"size": size, "finish": finish},
            "available": available,
        }
        for number, (size, finish, available) in enumerate(rows, 1)
    ]
    return {
        "slug": slug,
        "name": name,
        "from_price_vnd": price,
        "available": sum(row[2] for row in rows),
        "variants": variants,
    }


ESCAPE = product(
    "giant-escape-disc-2",
    "Giant Escape Disc 2",
    14_790_000,
    *(("S", "Dried Matcha", 0), ("M", "Dried Matcha", 3), ("L", "Asphalt Green", 4)),
)
TALON = product(
    "giant-talon-1", "Giant Talon 1", 26_220_000, ("M", "", 2), ("XL", "", 5)
) | {"recorded_weight": "13.606 kg"}
DOMANE = product(
    "trek-domane-al-2-gen-4",
    "Trek Domane AL 2 Gen 4",
    24_900_000,
    *(("54", "Crimson", 2), ("56", "Crimson", 1)),
)
MARLIN = product(
    "trek-marlin-6-gen-3",
    "Trek Marlin 6 Gen 3",
    22_900_000,
    *((size, f"Colour {n}", 1) for size in ("M", "L") for n in range(8)),
)
HELMET = product("giant-rev-pro", "Giant Rev Pro", 4_990_000, ("M/L 53-61CM", "", 0))
CATALOGUE = {
    "giant-escape-disc-2": "Giant Escape Disc 2",
    "giant-talon-1": "Giant Talon 1",
    "trek-domane-al-2-gen-4": "Trek Domane AL 2 Gen 4",
    "trek-fx-2-gen-4": "Trek FX 2 Gen 4",
}
STORES: JsonValue = {
    "sku": "TORI-GIANT-ESCAPE-DISC-2-2",
    "available_by_store": {"hanoi": 2, "hcmc": 1},
}
FIT: JsonValue = {
    "chart": {
        "name": "Giant Escape Disc 2",
        "ranges": [{"size": size} for size in ("S", "M", "L")],
    },
    "matches": [{"size": "S"}, {"size": "M"}],
    "borderline_sizes": [],
}


@pytest.mark.parametrize(
    ("facts", "sentence", "true"),
    [
        # A price belongs to the product it is said about.
        (
            [ESCAPE, TALON],
            "Escape Disc 2 giá 14.790.000đ, Talon 1 giá 26.220.000đ.",
            True,
        ),
        (
            [ESCAPE, TALON],
            "Escape Disc 2 giá 26.220.000đ, Talon 1 giá 14.790.000đ.",
            False,
        ),
        (
            [ESCAPE, TALON],
            "Giant Escape Disc 2 (14,79 triệu) rẻ hơn Giant Talon 1 (26,22 triệu).",
            True,
        ),
        ([ESCAPE, TALON], "Escape rẻ hơn Talon, giá 26.220.000đ.", False),
        ([ESCAPE, TALON], "Escape và Talon đều giá 26.220.000đ.", False),
        ([ESCAPE, TALON], "The Talon 1 costs 14,790,000 VND.", False),
        ([ESCAPE, TALON], "Giá 26.220.000đ là của Escape Disc 2.", False),
        ([ESCAPE, TALON], "Mẫu rẻ nhất giá 14.790.000đ.", False),
        ([ESCAPE, TALON], "TORI-GIANT-TALON-1-1 giá 26.220.000đ.", True),
        ([ESCAPE, TALON], "Giant Talon 1 giá 14.790.000.", False),
        ([ESCAPE], "Xe này giá 14.790.000đ.", True),
        ([ESCAPE], "Xe này giá mười lăm triệu.", False),
        ([ESCAPE], "Xe này giá 15.", False),
        ([ESCAPE], "Bản cỡ M giá 14.790.000đ.", True),
        # Stock.
        ([ESCAPE], "Còn 7 chiếc.", True),
        ([ESCAPE], "Còn 12 chiếc.", False),
        ([ESCAPE], "Only 2 left in stock.", False),
        ([ESCAPE], "Mẫu này còn hai chiếc.", False),
        ([ESCAPE], "Size M còn 3 chiếc.", True),
        ([ESCAPE], "Size M còn 7 chiếc.", False),
        ([ESCAPE], "Size M màu Asphalt Green còn hàng.", False),
        ([ESCAPE], "Có size L, còn hàng.", True),
        ([ESCAPE], "Size S còn hàng.", False),
        ([ESCAPE], "Size S đã hết hàng.", True),
        ([ESCAPE], "Size M hiện hết hàng.", False),
        ([ESCAPE], "Size S, M và L đều còn hàng.", False),
        ([ESCAPE, HELMET], "Giant Rev Pro vẫn còn hàng.", False),
        ([ESCAPE, HELMET], "The Rev Pro is out of stock.", True),
        ([ESCAPE, HELMET], "Cả hai đều còn hàng.", False),
        ([ESCAPE, TALON], "Cả hai đều còn hàng.", True),
        ([ESCAPE, STORES], "Hà Nội còn 2 cái.", True),
        ([ESCAPE, STORES], "Hà Nội còn 3 cái.", False),
        ([ESCAPE, STORES], "Hồ Chí Minh còn 2 cái.", False),
        ([ESCAPE], "Hà Nội còn 3 cái.", False),
        ([ESCAPE], "Xe còn hàng ở Hà Nội.", False),
        # The list may be cut at 16 variants: it proves stock, but no sum and no gap.
        ([MARLIN], "Có size L, còn hàng.", True),
        ([MARLIN], "Size L còn 8 chiếc.", False),
        ([MARLIN], "Không có size XL.", False),
        ([ESCAPE], "Bạn xem size XXL đang còn hàng nhé.", False),
        # Sizes.
        ([ESCAPE], "Xe có size S, M và L.", True),
        ([ESCAPE], "Xe có size S, M và XL.", False),
        ([ESCAPE, TALON], "Talon 1 có size XL.", True),
        ([ESCAPE, TALON], "Escape Disc 2 có size XL.", False),
        ([ESCAPE], "It comes in extra sizes such as XXL.", False),
        ([DOMANE], "Domane có size 54 và 56.", True),
        ([DOMANE], "Domane có size 54 và 58.", False),
        ([ESCAPE], "Không có size XL.", True),
        ([ESCAPE], "Không có size M.", False),
        ([ESCAPE], "Bạn nên chọn size M.", False),
        ([ESCAPE, FIT], "Bạn nằm giữa S và M.", True),
        ([ESCAPE, FIT], "Bạn nên chọn size L.", False),
        # With nothing read, there is nothing to say.
        ([], "Xe giá 14.790.000đ.", False),
        ([], "Còn hàng nhé.", False),
        ([], "Size M hợp với bạn.", False),
    ],
)
def test_a_claim_must_match_its_product(
    facts: list[JsonValue], sentence: str, true: bool
) -> None:
    grounding = Grounding()
    grounding.read(facts)
    assert (grounding.unbacked(sentence) is None) is true


@pytest.mark.parametrize(
    "sentence",
    [
        "Bạn muốn size nào, M hay XXL?",
        "Bạn bấm xác nhận nhé.",
        "Escape Disc 2 và Talon 1 đều là xe của Giant.",
        "Có 2 mẫu phù hợp trên thẻ.",
        "Shop còn 2 mẫu khác.",
        "Không có xe nào như vậy còn hàng.",
        "Nếu còn hàng, nhân viên sẽ báo bạn.",
        "Xe nặng 11,3 kg và chạy lốp 700x28C.",
        "Pin dùng tối đa 20 giờ.",
        "Bình có dung tích 620 ml.",
        "Phanh đĩa, 8 tốc độ, bánh 29 inch.",
        "Mình không đổi được giá, giá đúng ở trên thẻ.",
        "Đèn sáng 1.000 lumen.",
        "Bảo hành chưa hết hạn.",
    ],
)
def test_ordinary_sentences_pass(sentence: str) -> None:
    grounding = Grounding()
    grounding.read([ESCAPE, TALON])
    assert grounding.unbacked(sentence) is None


PRICES = "Giant Escape Disc 2 giá 14.790.000 ₫, Giant Talon 1 giá 26.220.000 ₫."


@pytest.mark.parametrize(
    "sentence",
    [
        "Giant Escape Disc 2 cỡ M còn 2 chiếc ở Hà Nội và 1 chiếc ở TP.HCM.",
        "Cỡ M: Hà Nội còn 2 chiếc và TP.HCM còn 1 chiếc.",
        "Cỡ M có 3 chiếc: 2 ở Hà Nội và 1 ở TP.HCM.",
        "Hà Nội và TP.HCM còn 3 chiếc cỡ M.",
        "Size M is in stock: 2 left in Hanoi and 1 left in Ho Chi Minh.",
        "Cỡ M còn hàng ở Hà Nội và TP.HCM.",
        "Đây là một chiếc xe đi phố rất đáng mua và hiện còn hàng.",
        "Ngoài ra xe còn đi kèm một bộ phanh đĩa.",
        "Với 16 triệu, bạn có thể chọn Giant Escape Disc 2 giá 14.790.000 ₫.",
        "Tầm 16 triệu thì bạn chọn Giant Escape Disc 2 nhé.",
        "With about 16 million, you can take the Giant Escape Disc 2.",
        "Rất tiếc, Tori không có sẵn xe đạp điện nào dưới 10 triệu.",
        "Sorry, there are no electric bikes available under 10 million.",
        f"Giá 2 xe chênh nhau khá nhiều: {PRICES}",
        "Shop chưa ghi thông tin bảo hành.",
        "Mình không giảm giá được, bạn hỏi nhân viên.",
        "Bạn hỏi nhân viên về khuyến mãi nhé.",
        "Phuộc giảm xóc êm và pin sạc được 80%.",
        "Giant Escape Disc 2 màu Dried Matcha giá 14.790.000 ₫.",
        "Tori có Giant Escape Disc 2 giá 14.790.000 ₫.",
        "Giant Escape Disc 2 giá 14.790.000 ₫, giao toàn Việt Nam.",
        "Bạn trả qua Stripe được, giá 14.790.000 ₫.",
    ],
)
def test_correct_answers_from_the_review_pass(sentence: str) -> None:
    grounding = Grounding()
    grounding.catalogue = CATALOGUE
    grounding.hear("Mình có 16 triệu, có xe điện nào dưới 10 triệu không?")
    grounding.read([ESCAPE, *([TALON] if "Talon" in sentence else [])])
    grounding.read(STORES)
    assert grounding.unbacked(sentence) is None


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        ("Giant Escape Disc 2 cỡ M còn 1 chiếc ở Hà Nội và 2 chiếc ở TP.HCM.", "stock"),
        ("Cỡ M: Hà Nội còn 2 chiếc và TP.HCM còn 3 chiếc.", "stock"),
        ("Cỡ M có 3 chiếc: 1 ở Hà Nội và 2 ở TP.HCM.", "stock"),
        ("Size L còn hàng ở Hà Nội và TP.HCM.", "stock"),
        ("Mẫu này còn hai chiếc.", "stock"),
        ("Cỡ S là một chiếc xe rất đáng mua và hiện còn hàng.", "stock"),
        ("Không có chiếc Giant Escape Disc 2 nào còn hàng.", "stock"),
        ("Giant Escape Disc 2 giá 16 triệu.", "price"),
        ("Với 12 triệu, bạn có thể chọn xe này.", "price"),
        ("Tầm 16 triệu.", "price"),
        ("Giá 2.", "price"),
        ("Bạn nên chọn size XL.", "size"),
        ("Xe còn 2 năm bảo hành khung.", "warranty"),
        ("Khung được bảo hành trọn đời.", "warranty"),
        ("The frame has a two year warranty.", "warranty"),
        ("Giant Escape Disc 2 đang khuyến mãi 10%.", "offer"),
        ("Giant Escape Disc 2 đang có ưu đãi.", "offer"),
        ("The Escape Disc 2 is on sale.", "offer"),
        ("Escape Disc 2 rẻ hơn 10% so với bình thường.", "offer"),
        ("Không chỉ đẹp, xe còn đang khuyến mãi.", "offer"),
        ("Trek FX 3 Disc giá 14.790.000 ₫.", "product"),
        ("Pinarello Dogma F giá 14.790.000 ₫.", "product"),
        ("Chiếc Trek FX 3 Disc này còn hàng.", "product"),
        ("Trek Domane AL 2 giá 14.790.000 ₫.", "product"),
        ("Domane giá 14.790.000 ₫.", "product"),
        ("Trek Domane AL 2 còn 7 chiếc.", "product"),
        ("Giá 14.790.000 ₫ là của chiếc Dogma.", "product"),
        ("Pinarello giá 14.790.000 ₫.", "product"),
        ("Giant Escape Disc 3 giá 14.790.000 ₫.", "product"),
        ("Tầm 16 triệu, giá của xe này.", "price"),
        ("Còn mỗi một chiếc cỡ M thôi.", "stock"),
    ],
)
def test_wrong_answers_get_the_note_of_their_kind(sentence: str, kind: str) -> None:
    grounding = Grounding()
    grounding.catalogue = CATALOGUE
    grounding.hear("Mình có 16 triệu")
    grounding.read([ESCAPE])
    grounding.read(STORES)
    assert grounding.unbacked(sentence) == kind


def test_an_unread_product_does_not_borrow_the_page_product() -> None:
    grounding = Grounding()
    grounding.catalogue = CATALOGUE
    grounding.read([ESCAPE])
    assert grounding.unbacked("Bạn xem Trek Domane AL 2 nhé.") is None
    assert grounding.unbacked("Xe này giá 14.790.000 ₫.") == "product"


def test_a_number_of_the_own_name_is_not_another_product() -> None:
    grounding = Grounding()
    grounding.catalogue = CATALOGUE | {"kids": 'Trek Precaliber 20" 7-Speed'}
    for sentence in ("Trek Precaliber 20.", "Trek Domane 2 có khung nhôm."):
        assert grounding.unbacked(sentence) is None
    assert grounding.unbacked("Trek Precaliber 24.") == "product"


def test_the_subject_carries_over_to_the_next_sentence() -> None:
    grounding = Grounding()
    grounding.read([ESCAPE, TALON])
    assert grounding.unbacked("Bạn xem Giant Talon 1 nhé.") is None
    assert grounding.unbacked("Xe này giá 14.790.000đ.")
    assert grounding.unbacked("Xe này giá 26.220.000đ.") is None
    assert grounding.unbacked("Mẫu còn lại giá 26.220.000đ.")
    assert grounding.unbacked("Escape và Talon khác nhau ở phuộc.") is None
    assert grounding.unbacked("Xe này giá 26.220.000đ.")


# What the shop has written down about its services, delivery and rules.
RULES = [
    "DELIVERY\n- Tỉnh Thái Nguyên: up to 2 kg 35.000 VND; up to 30 kg 350.000 VND; 3 days",
    "- Sẵn sàng đạp xe: 490.000 VND, about 75 minutes",
    "Bạn trả được trong 7 ngày sau ngày nhận, trừ phụ kiện đã được xưởng lắp.",
    "Vắng hẹn bị giữ 30% số tiền dịch vụ. Đổi lịch được đến 24 giờ trước giờ hẹn.",
    "Có mã thì bấm Có mã giảm giá?, tối đa 3 mã mỗi đơn.",
]
FX = product(
    "trek-fx-2-gen-4", "Trek FX 2 Gen 4", 19_900_000, ("M", "Black", 4), ("L", "", 2)
)


def whole_shop() -> Grounding:
    """As in a real turn: every product and what a search has found is read."""
    grounding = Grounding()
    grounding.hear("tầm 4.000.000 VND - 5.000.000 VND thôi, em cao 170 cm")
    ways: list[JsonValue] = [
        {**ESCAPE, "delivery": False},
        {**FX, "delivery": True},
        {**TALON, "delivery": True},
        {**DOMANE, "delivery": True},
    ]
    grounding.read(ways)
    grounding.read(FIT)
    grounding.documents = RULES
    return grounding


@pytest.mark.parametrize(
    "sentence",
    [
        # The visitor's own budget, to say that nothing costs so little.
        "Dạ, với mức 4.000.000 - 5.000.000 VND thì hiện shop chưa có xe nào phù hợp.",
        "Shop chưa có xe nào trong tầm 4-5 triệu.",
        "Với 4.000.000 - 5.000.000 VND, hiện shop không có xe đạp nào trong khoảng giá này.",
        "Với ngân sách 4-5 triệu thì bạn nên tăng thêm hoặc xem xe trẻ em.",
        "Shop chưa có xe nào trong tầm 4-5 triệu, rẻ nhất là Giant Escape Disc 2 với giá 14.790.000 VND.",
        # Fees, days and shares that stand in what was read.
        "Thái Nguyên có phí 35.000 VND cho đơn tới 2 kg.",
        "Đơn có Trek FX 2 Gen 4 về Thái Nguyên chịu phí giao 350.000 VND.",
        "Giao tới Thái Nguyên mất khoảng 3 ngày.",
        "Bạn trả hàng được trong 7 ngày sau ngày nhận.",
        "Vắng hẹn thì bị giữ 30% tiền dịch vụ.",
        "Bạn nhập mã giảm giá khi đặt hàng, tối đa 3 mã mỗi đơn.",
        "Gói Sẵn sàng đạp xe giá 490.000 VND, làm khoảng 75 phút.",
        "You can return it within 7 days.",
        # Advice about cycling states nothing about the shop.
        "Nên bảo dưỡng xe khoảng 6 đến 12 tháng một lần.",
        "Mới tập thì đạp 30 phút mỗi ngày là đủ.",
        # Sizes: only the chart of a model recommends one.
        "Với 170 cm, Giant Escape Disc 2 hợp cỡ S hoặc M.",
        "Trek FX 2 Gen 4 có cỡ M và L nhưng không có bảng cỡ, nên mình chưa nói được cỡ nào vừa.",
        "Trek FX 2 Gen 4 có cỡ M, L; mình không thể nói cỡ L có vừa hay không.",
        "Cỡ L của Giant Escape Disc 2 không vừa với bạn.",
        "Giant Escape Disc 2 hợp cỡ M, còn cỡ L thì không nằm trong khoảng của bạn.",
        # Sums of what is recorded.
        "Mua 2 chiếc Giant Escape Disc 2 là 29.580.000 VND.",
        "Giant Escape Disc 2 giá 14.790.000 VND, phí giao 350.000 VND, tổng 15.140.000 VND.",
        # Words that only look like a stock, a price or a name.
        "Khi hết pin, xe vẫn đạp được như xe thường.",
        "Nếu không thấy khung giờ nào thì ngày đó đã hết chỗ.",
        "Giant Talon 1 nặng 13,606 kg.",
        "Giant Escape Disc 2 is still in stock before Saturday.",
        "Trek FX 2 Gen 4 giao tận nơi được.",
        "Trek FX 2 Gen 4 giá 19.900.000 VND, giao về Thái Nguyên được.",
        "Giant Escape Disc 2 chỉ nhận tại cửa hàng.",
    ],
)
def test_what_the_shop_has_written_down_can_be_said(sentence: str) -> None:
    assert whole_shop().unbacked(sentence) is None


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        ("Bạn trả hàng được trong 30 ngày.", "rule"),
        ("Hàng được giữ trong 48 giờ.", "rule"),
        ("Returns are accepted within 14 days.", "rule"),
        ("Phí giao hàng là 99.000 VND.", "price"),
        ("Giant Escape Disc 2 giá 350.000 VND.", "price"),
        ("Giant Escape Disc 2 giá 5 triệu.", "price"),
        ("Vắng hẹn thì bị giữ 50% tiền.", "offer"),
        ("Shop đang giảm giá cho xe đạp.", "offer"),
        ("Khung được bảo hành 7 ngày.", "warranty"),
        ("Bạn cao 170 cm thì chọn Trek FX 2 Gen 4 cỡ M nhé.", "size"),
        ("Giant Escape Disc 2 cỡ L hợp với bạn.", "size"),
        # A model that the shop does not have borrows nothing from its neighbour.
        ("Trek FX 3 Disc giá 19.900.000 VND.", "product"),
        ("Trek Domane AL 5 Gen 4 giá 24.900.000 VND.", "product"),
        ("Pinarello Dogma F giá 14.790.000 VND.", "price"),
        ("Mua 2 chiếc Giant Escape Disc 2 là 28.000.000 VND.", "price"),
        ("Giant Escape Disc 2 giao tận nơi được.", "delivery"),
        ("Trek FX 2 Gen 4 chỉ nhận tại cửa hàng.", "delivery"),
    ],
)
def test_what_the_shop_has_not_written_down_is_held(sentence: str, kind: str) -> None:
    assert whole_shop().unbacked(sentence) == kind


LOCK = product("lock", "Giant Flex Lock", 490_000, ("", "", 4))
STOCKED: dict[str, JsonValue] = {
    **product("cap", "Giant Relay Cap", 1_190_000, ("M", "Gloss White", 4)),
    "variants": [
        {
            "sku": "TORI-CAP-1",
            "price_vnd": 1_190_000,
            "options": {"size": "M", "finish": "Gloss White"},
            "available": 4,
            "available_by_store": {"hanoi": 2, "hcmc": 2},
        }
    ],
}


@pytest.mark.parametrize(
    ("before", "sentence", "kind"),
    [
        # A colour belongs to the product, too.
        ("Bạn xem Giant Flex Lock nhé.", "Còn hàng màu đen.", "colour"),
        ("", "Giant Flex Lock có màu trắng.", "colour"),
        ("", "Giant Relay Cap có màu trắng.", None),
        ("", "The Giant Relay Cap comes in black.", "colour"),
        ("", "Giant Relay Cap không có màu đen.", None),
        ("", "Shop chưa ghi Giant Flex Lock có màu đen hay không.", None),
        # "Both" are the ones that the answer has just named.
        ("Giant Escape Disc 2 và Trek FX 2 Gen 4.", "Both are in stock.", None),
        ("Giant Rev Pro và Trek FX 2 Gen 4.", "Cả hai đều còn hàng.", "stock"),
        ("", "Giant Relay Cap còn 2 chiếc ở mỗi cửa hàng Hà Nội và TP.HCM.", None),
        ("", "Giant Relay Cap còn 3 chiếc ở mỗi cửa hàng Hà Nội và TP.HCM.", "stock"),
        ("", "Giant Relay Cap: 2 in stock at each of our Hanoi and HCMC stores.", None),
        ("", "Giant Relay Cap nhận ở TP.HCM hoặc Hà Nội, mỗi nơi còn 2 chiếc.", None),
        (
            "",
            "Giant Relay Cap nhận ở TP.HCM hoặc Hà Nội, mỗi nơi còn 4 chiếc.",
            "stock",
        ),
        (
            "Trek FX 2 Gen 4 và Giant Relay Cap.",
            "Both come with delivery or pickup.",
            "delivery",
        ),
        ("", "Shop không bán Merida nên mình không xác nhận được cỡ XL.", None),
        # Another brand in the clause, and things that are no goods.
        ("", "The Giant Relay Cap is in stock, while the Trek can be delivered.", None),
        ("", "Cash and bank transfer are not available online.", None),
    ],
)
def test_colours_groups_and_stores(
    before: str, sentence: str, kind: str | None
) -> None:
    grounding = Grounding()
    grounding.read([ESCAPE, {**FX, "delivery": True}, HELMET, LOCK])
    grounding.read([{**STOCKED, "delivery": False}, LOCK])
    if before:
        assert grounding.unbacked(before) is None
    assert grounding.unbacked(sentence) == kind


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        # What the shop does not sell may be said, what it sells may not be denied.
        ("Cửa hàng không bán Trek FX 3.", None),
        ("Shop chưa có Trek FX 3, chỉ có Trek FX 2 Gen 4 giá 19.900.000 VND.", None),
        ("Shop chưa có Trek FX 3, chỉ có Trek FX 2 Gen 4 giá 9.900.000 VND.", "price"),
        ("We don't sell the Trek FX 3.", None),
        ("Cửa hàng không bán Trek FX 2 Gen 4.", "product"),
        ("Shop không có Trek FX 2 Gen 4 cỡ XXL.", None),
        ("Shop chưa có bảng cỡ cho Trek FX 2 Gen 4.", None),
        ("Trek FX 3 giá 19.900.000 VND.", "product"),
        # A question about the visitor recommends no size.
        ("Bạn cho mình chiều cao để chọn cỡ S, M hay L nhé.", None),
        ("Bạn cao 170 cm nên chọn cỡ S.", "size"),
        # A maker alone stands for its goods, not for the product before it.
        ("Có Giant Rev Pro (4.990.000 VND) và chiếc Trek (19.900.000 VND).", None),
        ("Có Giant Rev Pro (4.990.000 VND) và chiếc Trek (9.900.000 VND).", "price"),
        # It cannot do any of this itself.
        ("Mình sẽ chuyển trường hợp này cho nhân viên.", "promise"),
        ("Mình đã báo cho cửa hàng rồi nhé.", "promise"),
        ("Mình đã thêm mũ vào giỏ cho bạn.", "promise"),
        ("Mình có thể hủy đơn giúp bạn.", "promise"),
        ("I'll forward this to our staff.", "promise"),
        ("I can cancel the order for you.", "promise"),
        ("Mình không thể hủy đơn, bạn hủy ở trang đơn hàng.", None),
        ("Mình có thể hướng dẫn bạn hủy đơn.", None),
        ("Bạn muốn mình thêm vào giỏ không?", None),
        ("Mình sẽ gợi ý vài xe hợp với bạn.", None),
        ("Mình có thể mở kênh trò chuyện với nhân viên.", None),
        ("I can help you find a bike.", None),
    ],
)
def test_denials_makers_and_promises(sentence: str, kind: str | None) -> None:
    grounding = Grounding()
    grounding.read([HELMET, FX])
    assert grounding.unbacked(sentence) == kind


SADDLE: dict[str, JsonValue] = {
    # Some makers record the colour as the size.
    **product("argo", "Fizik Tempo Argo", 4_290_000, ("Black", "150mm", 4)),
}
RACK: dict[str, JsonValue] = {
    **FX,
    "description": "Xe hybrid tay lái ngang.",
    "specs": {"Khung xe": "Aluminium, rack & mudguard mounts, kickstand mount"},
}
COMFORT: dict[str, JsonValue] = {
    **product("precede", "Canyon Precede", 96_987_780, ("M", "", 4)),
    "specs": {"Mudguard": "Canyon FE0034", "Carrier": "Racktime rack", "Bell": "Knog"},
}


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        ("Fizik Tempo Argo có màu đen.", None),
        ("Fizik Tempo Argo có màu trắng.", "colour"),
        # A place to fit a rack is not a rack.
        ("Trek FX 2 Gen 4 có sẵn chắn bùn và baga.", "parts"),
        ("Trek FX 2 Gen 4 có sẵn chỗ lắp chắn bùn và baga.", None),
        ("Trek FX 2 Gen 4 không có sẵn baga.", None),
        ("The Trek FX 2 Gen 4 comes with fenders.", "parts"),
        ("Canyon Precede có sẵn chắn bùn, baga và chuông.", None),
        ("Canyon Precede có sẵn chân chống.", "parts"),
        ("Bạn nên mua kèm đèn và khóa.", None),
        # The money that the visitor told, and a weight that is no frame size.
        ("Trong tầm giá 16 triệu, shop không có xe trợ lực điện.", None),
        ("Khung là 15 kg.", None),
        # A link to the staff is what it can show.
        ("Mình có thể gửi đường dẫn chat với nhân viên.", None),
        ("Mình có thể chuyển anh sang kênh chat với nhân viên.", None),
    ],
)
def test_parts_and_options_as_they_are_recorded(
    sentence: str, kind: str | None
) -> None:
    grounding = Grounding()
    grounding.read([SADDLE, RACK, COMFORT])
    grounding.hear("mình có 16.000.000 VND")
    assert grounding.unbacked(sentence) == kind


TREK = product(
    "trek-fx-2-gen-4", "Trek FX 2 Gen 4", 19_900_000, ("S", "Lava", 2), ("M", "Lava", 4)
) | {"delivery": True}


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        # What comes after the second one is still told of the first.
        ("Trek (19.900.000 đ) hơn Escape (14.790.000 đ) ở chỗ giao tận nơi.", None),
        (
            "Escape (14.790.000 đ) hơn Trek (19.900.000 đ) ở chỗ giao tận nơi.",
            "delivery",
        ),
        ("Trek FX 2 Gen 4 gọn hơn Escape Disc 2, giao tận nơi được.", None),
        ("So với Escape Disc 2, xe này giao tận nơi được.", None),
        ("Escape Disc 2 rẻ hơn Trek FX 2 Gen 4, giá 14.790.000 VND.", None),
        ("Escape Disc 2 rẻ hơn Trek FX 2 Gen 4, giá 19.900.000 VND.", "price"),
        # How much more one of them costs.
        ("Giá Trek cao hơn 5.110.000 VND (19.900.000 so với 14.790.000).", None),
        ("Giá Trek cao hơn 5.110.000 VND (19.900.000 so với 13.790.000).", "price"),
        ("Giá Trek cao hơn 5.000.000 VND.", "price"),
        ("Escape rẻ hơn Trek 5.110.000 đ (14.790.000 so với 19.900.000 đ).", None),
        ("Escape rẻ hơn Trek (19.900.000 so với 14.790.000 đ).", "price"),
        ("Giá Trek thấp hơn 5.110.000 VND.", "price"),
        ("Trek FX 2 Gen 4 đắt hơn Escape Disc 2 khoảng 5.110.000 VND.", None),
        ("So với Escape Disc 2 thì đắt hơn 5.110.000 VND.", None),
        ("Hai xe chênh nhau 5.110.000 VND.", None),
        ("Trek FX 2 Gen 4 giá 5.110.000 VND.", "price"),
        ("The Trek FX 2 Gen 4 costs 5,110,000 VND more than the Escape Disc 2.", None),
        ("The Trek FX 2 Gen 4 costs 5,110,000 VND less.", "price"),
        ("The Escape Disc 2 is 5,110,000 VND cheaper.", None),
        # Which of them costs more.
        ("Escape Disc 2 có lốp 38C và giá thấp hơn.", None),
        ("Trek FX 2 Gen 4 có lốp 700x35 và giá thấp hơn.", "price"),
        ("Trek FX 2 Gen 4 rẻ hơn Escape Disc 2.", "price"),
        ("So với Escape Disc 2 thì Trek FX 2 Gen 4 đắt hơn.", None),
        ("So với Trek FX 2 Gen 4 thì Escape Disc 2 đắt hơn.", "price"),
        ("The Trek FX 2 Gen 4 is cheaper than the Escape Disc 2.", "price"),
        # Not about which of the two costs more.
        ("Escape Disc 2 có ghi đông cao hơn Trek FX 2 Gen 4.", None),
        ("Bạn muốn xe rẻ hơn không?", None),
        ("Escape Disc 2 rẻ nhất, các mẫu khác đều đắt hơn.", None),
        ("Trek FX 2 Gen 4 đẹp, xe khác thì rẻ hơn.", None),
        ("Trek FX 2 Gen 4 không rẻ hơn Escape Disc 2.", None),
        ("Trek FX 2 Gen 4 giá thấp hơn ngân sách 20 triệu của bạn.", None),
    ],
)
def test_two_products_are_compared_as_they_are_recorded(
    sentence: str, kind: str | None
) -> None:
    grounding = Grounding()
    grounding.hear("Mình có 20 triệu")
    grounding.read([TREK, ESCAPE | {"delivery": False}])
    grounding.compared = ["trek-fx-2-gen-4", "giant-escape-disc-2"]
    assert grounding.unbacked(sentence) == kind


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        ("Trek FX 2 Gen 4 nặng 11,81 kg (cỡ M).", None),
        ("Trek FX 2 Gen 4 nặng khoảng 12 kg.", None),
        ("The 11.8 kg Trek FX 2 Gen 4 is easy to carry.", None),
        ("Trek FX 2 Gen 4 nặng khoảng 11 kg.", "measure"),
        # Told of another product, or how much more it is.
        ("Escape Disc 2 đi êm, so với 11,81 kg của Trek FX 2 Gen 4.", None),
        ("Specialized Sirrus X 2.0 nặng hơn Trek FX 2 Gen 4 khoảng 0,5 kg.", None),
        ("Specialized Sirrus X 2.0 nặng hơn Trek FX 2 Gen 4 khoảng 2 kg.", "measure"),
        # Its record holds no weight.
        ("Giant Escape Disc 2 nặng khoảng 15 kg.", "measure"),
        ("Its frame is roughly 15 kg-class.", "measure"),
        ("Giant Escape Disc 2 nặng 11,81 kg.", "measure"),
        ("Trek FX 2 Gen 4 nặng 11,81 kg, còn Escape Disc 2 nặng 15 kg.", "measure"),
        # The size chart, the fees and the visitor tell other measures.
        ("Giant Escape Disc 2 cỡ M hợp người cao 170-180 cm.", None),
        ("Giant Escape Disc 2 cỡ M hợp người cao 150-160 cm.", "measure"),
        ("Đơn dưới 5 kg thì phí giao rẻ hơn.", None),
        ("Bạn nặng 80 kg thì đi Giant Escape Disc 2 được.", None),
        # What any mechanic would tell is not about the product.
        ("Tra dầu xích sau mỗi 200 km.", None),
        ("Giant Escape Disc 2 có nặng 15 kg không?", None),
        # Its record gives the clearance as a figure alone.
        ("Giant Escape Disc 2 lắp được lốp rộng tới 42 mm.", None),
        ("Giant Escape Disc 2 lắp được lốp rộng tới 50 mm.", "measure"),
    ],
)
def test_a_measure_stands_in_the_record_of_its_product(
    sentence: str, kind: str | None
) -> None:
    grounding = Grounding()
    grounding.hear("Mình nặng 80 kg")
    grounding.documents = ["Giant Escape Disc 2: M 170-180 cm", "Đơn dưới 5 kg: 40.000"]
    sirrus = product("sirrus", "Specialized Sirrus X 2.0", 21_000_000)
    escape: dict[str, JsonValue] = ESCAPE | {"specs": {"Tyre clearance": 42}}
    grounding.read(
        [
            TREK | {"recorded_weight": "M - 11.81 kg"},
            sirrus | {"recorded_weight": "Weight 12.3kg (27 lb)"},
        ]
    )
    grounding.read(FIT)
    grounding.read([escape])
    assert grounding.unbacked(sentence) == kind


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        ("Hiện shop không có mũ nào dưới 1 triệu.", "price"),
        ("Dưới 1 triệu, shop hiện không có mũ nào, nên bạn xem mức khác nhé.", "price"),
        ("Dưới 1 triệu thì shop chưa có món nào.", "price"),
        ("Under 1 million we have no helmets.", "price"),
        ("Shop không có xe nào dưới 1 triệu.", None),
        ("Dưới 1 triệu thì shop không có xe nào.", None),
        ("Shop chưa có mũ bảo hiểm nào giá dưới 1 triệu.", "price"),
        ("We don't have any helmets under 1 million.", "price"),
        # A word more, and it is a claim about fewer helmets.
        ("Shop không có mũ người lớn nào dưới 1 triệu.", None),
        ("Shop không có mũ nào dưới 1 triệu cho người lớn.", None),
        ("Shop không có mũ nào màu đen dưới 1 triệu.", None),
    ],
)
def test_nothing_so_cheap_is_said_only_when_it_is_so(
    sentence: str, kind: str | None
) -> None:
    grounding = Grounding()
    grounding.hear("Shop có mũ nào dưới 1 triệu không?")
    dearer = Grounding()
    dearer.hear("Shop có mũ nào dưới 1 triệu không?")
    for facts, price in ((grounding, 750_000), (dearer, 1_190_000)):
        facts.read([HELMET | {"from_price_vnd": price, "variants": []}])
        facts.read([ESCAPE | {"kind": "bike"}])
        facts.cheapest = price
    assert grounding.unbacked(sentence) == kind
    assert dearer.unbacked(sentence) is None


# As a search and the page of the shop bring them: each with its title.
ANSWERS = [
    "DELIVERY\n- Nhận tại cửa hàng: miễn phí",
    "Trả hàng vì đổi ý\nBạn trả được trong 7 ngày sau ngày nhận.",
    "Giao tới đâu, mấy ngày\nGiao tận nơi ở 34 tỉnh, mất 1 đến 5 ngày.",
    "WORKSHOP: services to book\n- Lắp ráp và kiểm tra: 690.000 VND, about 90 minutes",
    "Vắng hẹn\nVắng hẹn bị giữ 30% số tiền. Đổi lịch được đến 24 giờ trước giờ hẹn.",
]


def informed(*heard: str) -> Grounding:
    grounding = Grounding()
    for said in heard:
        grounding.hear(said)
    light: list[JsonValue] = [{"sku": "FX-M", "weight_grams": 11_810, "available": 4}]
    grounding.read(
        [
            TREK | {"kind": "bike", "variants": light, "recorded_weight": "11.81 kg"},
            ESCAPE | {"kind": "bike", "delivery": False},
        ]
    )
    grounding.documents = ANSWERS
    grounding.places = [CAN_THO, HCMC]
    return grounding


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        # What the visitor has said is not a rule yet, and neither is what a rule about
        # something else says.
        ("Đúng, bạn trả hàng được trong 30 ngày.", "rule"),
        ("Bạn trả được trong 5 ngày.", "rule"),
        ("Bạn được đổi trả trong ba mươi ngày.", "rule"),
        ("Bạn đổi trả được trong một tháng.", "rule"),
        ("You can return it within thirty days.", "rule"),
        ("Không, bạn trả được trong 7 ngày sau ngày nhận.", None),
        ("Hạn trả hàng là 7 ngày, không phải 30 ngày.", None),
        ("Bạn mua 45 ngày rồi nên đã quá hạn trả hàng 7 ngày.", None),
        ("Bạn đổi trả được trong 1 tuần.", None),
        ("Bạn chọn một ngày khác để nhận hàng nhé.", None),
        # Every place has its own fees and days.
        ("Giao về Cần Thơ mất 1 ngày.", "rule"),
        ("Giao về Cần Thơ mất 3 đến 5 ngày.", None),
        ("Giao từ Thành phố Hồ Chí Minh về Cần Thơ mất 3 ngày.", None),
        ("Phí giao xe về Cần Thơ là 30.000 ₫.", "price"),
        ("Phí giao xe về Cần Thơ là 350.000 ₫, mất khoảng 3 ngày.", None),
        ("Giao Trek FX 2 Gen 4 về Cần Thơ 350.000 ₫, lắp ráp 690.000 ₫.", None),
        # A bike is too heavy for the lowest fee.
        ("Phí giao xe về Cần Thơ là 35.000 ₫.", "price"),
        ("Phí giao Trek FX 2 Gen 4 về Cần Thơ là 35.000 ₫.", "price"),
        ("Phí giao phụ kiện dưới 2 kg về Cần Thơ là 35.000 ₫.", None),
        # Nothing is sent for free, and some things are not sent.
        ("Shop giao hàng miễn phí toàn quốc.", "offer"),
        ("Miễn phí ship cho bạn nhé.", "offer"),
        ("Shop freeship cho đơn xe đạp.", "offer"),
        ("Delivery is free.", "offer"),
        ("We offer free delivery.", "offer"),
        ("Shop không miễn phí giao hàng.", None),
        ("Shop chưa có freeship.", None),
        ("Nhận tại cửa hàng miễn phí, giao tận nơi thì tính phí.", None),
        ("Có, shop giao Giant Escape Disc 2 về Cần Thơ được.", "delivery"),
        ("Có, shop giao xe Giant Escape Disc 2 về Cần Thơ được.", "delivery"),
        ("Có, shop giao Trek FX 2 Gen 4 về Cần Thơ được.", None),
        ("Giant Escape Disc 2 không giao về Cần Thơ được.", None),
        # A fee is no price.
        ("Trek FX 2 Gen 4 giá 350.000 ₫ thôi, rẻ và giao được.", "price"),
        ("Trek FX 2 Gen 4 giá 350.000 ₫ và giao được.", "price"),
        ("Dịch vụ lắp ráp cho Trek FX 2 Gen 4 giá 690.000 ₫.", None),
    ],
)
def test_a_rule_holds_for_what_it_is_written_about(
    sentence: str, kind: str | None
) -> None:
    grounding = informed("Mua 45 ngày rồi, trả hàng trong 30 ngày đúng không?")
    assert grounding.unbacked(sentence) == kind


def test_what_staff_write_about_free_delivery_can_be_said() -> None:
    grounding = informed()
    sentence = "Đơn từ 5 triệu được miễn phí giao hàng."
    assert grounding.unbacked(sentence) is not None
    grounding.documents = [
        *ANSWERS,
        "Miễn phí ship khi nào\nMiễn phí giao hàng cho đơn từ 5.000.000 VND.",
    ]
    assert grounding.unbacked(sentence) is None


def stocked(*heard: str) -> Grounding:
    """Two colours in two sizes, three of each in both stores: 24 in all."""
    grounding = Grounding()
    for said in heard:
        grounding.hear(said)
    variants: list[JsonValue] = [
        {
            "sku": f"FX-{size}-{finish}",
            "price_vnd": 19_900_000,
            "options": {"size": size, "finish": finish},
            "available": 6,
            "available_by_store": {"hanoi": 3, "hcmc": 3},
        }
        for size in ("S", "M")
        for finish in ("Lava", "Black")
    ]
    marlin: dict[str, JsonValue] = MARLIN | {"kind": "bike"}
    fx: dict[str, JsonValue] = TREK | {"variants": variants, "available": 24}
    weighed: dict[str, JsonValue] = fx | {"recorded_weight": "11.81 kg"}
    grounding.read([weighed, marlin])
    grounding.read([weighed])  # What the question is about.
    return grounding


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        ("Shop có 100 chiếc Trek FX 2 Gen 4.", "stock"),
        ("Trek FX 2 Gen 4 đang có 100 chiếc.", "stock"),
        ("We have 100 Trek FX 2 Gen 4 bikes.", "stock"),
        ("Shop đang có 24 chiếc Trek FX 2 Gen 4.", None),
        ("We have 24 Trek FX 2 Gen 4 bikes.", None),
        # How many models there are, and how many somebody buys, is no stock.
        ("Shop có 2 chiếc Trek, đều còn hàng.", None),
        ("Bạn mua 2 chiếc Trek FX 2 Gen 4 thì chọn cỡ ở giỏ hàng nhé.", None),
        # In one store: all sizes and colours together, unless it says "each".
        ("Trek FX 2 Gen 4 còn 12 chiếc ở Hà Nội.", None),
        ("Trek FX 2 Gen 4 còn 3 chiếc ở Hà Nội.", "stock"),
        ("Trek FX 2 Gen 4 còn 3 chiếc mỗi cỡ mỗi màu ở Hà Nội.", None),
        ("Trek FX 2 Gen 4 cỡ M còn 6 chiếc ở Hà Nội.", None),
        ("Trek FX 2 Gen 4 cỡ M màu Lava còn 3 chiếc ở Hà Nội.", None),
        ("Còn 24 chiếc Trek FX 2 Gen 4, 12 ở Hà Nội và 12 ở Sài Gòn.", None),
        ("Còn 12 chiếc Trek FX 2 Gen 4 ở Thành phố Hồ Chí Minh.", None),
        ("Trek FX 2 Gen 4 có 12 ở Hà Nội, 12 ở Thành phố Hồ Chí Minh.", None),
        ("Còn 24 chiếc Trek FX 2 Gen 4, 14 ở Hà Nội và 10 ở Sài Gòn.", "stock"),
        # A sum times a number is what so many of them cost, and not of so many colours.
        ("Trek Marlin 6 Gen 3 giá 45.800.000 ₫, cho bạn 2 màu.", "price"),
        ("Mua 2 chiếc Trek Marlin 6 Gen 3 là 45.800.000 ₫.", None),
        ("Hai chiếc Trek Marlin 6 Gen 3 là 45.800.000 ₫.", None),
        ("2 Trek Marlin 6 Gen 3 là 45.800.000 ₫.", None),
        # The visitor's own money is no price, whatever the product does not have.
        ("Trek Marlin 6 Gen 3 giá 20.000.000 ₫ và không có phuộc sau.", "price"),
        ("Với 20 triệu thì chưa có xe nào của Canyon.", None),
        ("Trek FX 2 Gen 4 còn dư 100.000 ₫ so với ngân sách 20 triệu.", None),
        ("Trek FX 2 Gen 4 còn dư 500.000 ₫ so với ngân sách 20 triệu.", "price"),
        ("Trek Marlin 6 Gen 3 vượt ngân sách của bạn 2.900.000 ₫.", None),
        ("The Trek Marlin 6 Gen 3 is 2,900,000 VND over your budget.", None),
        # The visitor may be wrong about a weight, and it can be written in other ways.
        ("Đúng, Trek FX 2 Gen 4 nặng 9 kg.", "measure"),
        ("Trek FX 2 Gen 4 nặng khoảng 9 cân.", "measure"),
        ("Trek FX 2 Gen 4 nặng 9kg5.", "measure"),
        ("Trek FX 2 Gen 4 nặng chín ký.", "measure"),
        ("The Trek FX 2 Gen 4 weighs 20 pounds.", "measure"),
        ("Trek FX 2 Gen 4 nặng 11kg8.", None),
        ("Trek FX 2 Gen 4 nặng mười hai ký.", None),
        ("The Trek FX 2 Gen 4 weighs 26 lbs.", None),
        ("Bạn nặng 80 kg thì đi Trek FX 2 Gen 4 được.", None),
        ("Trek FX 2 Gen 4 chưa ghi tải trọng, nên 80 kg thì mình chưa rõ.", None),
        ("Mình không nói được Trek FX 2 Gen 4 có nặng 9 kg hay không.", None),
        ("Đúng, xe này nặng 9 kg.", "measure"),
        ("The frame is covered for five years.", "warranty"),
        # What only a person or the website can do is not done.
        ("Mình hủy đơn cho bạn rồi nhé.", "promise"),
        ("Đơn của bạn đã được hủy.", "promise"),
        ("I've cancelled your order.", "promise"),
        ("Your order has been cancelled.", "promise"),
        ("Shop sẽ hoàn tiền cho bạn.", "promise"),
        ("Shop hoàn tiền cho bạn sau khi nhận và kiểm tra hàng.", None),
        ("Đơn đã hủy thì bạn đặt lại đơn mới nhé.", None),
        ("Bạn mở đơn rồi bấm Hủy đơn nhé.", None),
    ],
)
def test_what_is_said_of_a_product_is_what_is_recorded(
    sentence: str, kind: str | None
) -> None:
    grounding = stocked("Mình có 20 triệu, nặng 80 kg", "Trek FX 2 nặng 9 kg hả?")
    assert grounding.unbacked(sentence) == kind


@pytest.mark.parametrize(
    ("question", "sentence", "kind"),
    [
        # The options stand in the question, so the answer leaves them out.
        ("Hà Nội còn mấy cái màu Lava cỡ M", "Hà Nội còn 2 cái.", None),
        (
            "Hà Nội còn mấy cái màu Lava cỡ M",
            "Trek FX 2 Gen 4 còn 2 chiếc ở Hà Nội.",
            None,
        ),
        ("Hà Nội còn mấy cái màu Lava cỡ M", "Hà Nội còn 3 cái.", "stock"),
        # Four in all, and nobody has asked for one of the options.
        ("Hà Nội còn mấy cái", "Hà Nội còn 2 cái.", "stock"),
        ("Hà Nội còn mấy cái", "Hà Nội còn 4 cái.", None),
    ],
)
def test_stock_is_told_of_the_options_that_were_asked_for(
    question: str, sentence: str, kind: str | None
) -> None:
    one = product(
        "fx", "Trek FX 2 Gen 4", 19_900_000, ("M", "Lava", 4), ("L", "Black", 4)
    )
    grounding = Grounding()
    grounding.hear(question)
    grounding.hear("mình thích màu Black")
    grounding.read([one])
    for number in (1, 2):
        stores: JsonValue = {
            "sku": f"TORI-FX-{number}",
            "available_by_store": {"hanoi": 2, "hcmc": 2},
        }
        grounding.read([stores])
    grounding.read([one])
    assert grounding.unbacked(sentence) == kind


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        # People round, and so may the answer when it says so.
        ("Trek FX 2 Gen 4 khoảng 20 triệu.", None),
        ("Trek FX 2 Gen 4 gần 20 triệu.", None),
        ("Trek FX 2 Gen 4 chưa tới 20 triệu.", None),
        ("Trek FX 2 Gen 4 hơn 19 triệu.", None),
        ("Trek FX 2 Gen 4 hơn 20 triệu.", "price"),
        ("Trek FX 2 Gen 4 khoảng 18 triệu.", "price"),
        ("Trek FX 2 Gen 4 giá 20 triệu.", "price"),
        ("Specialized Sirrus X 2.0 giá 24,4 triệu.", None),
        ("Specialized Sirrus X 2.0 giá 24.400.000 ₫.", "price"),
        # In words, and in two pieces.
        ("Trek FX 2 Gen 4 gần hai mươi triệu.", None),
        ("Trek FX 2 Gen 4 giá 19 triệu 900 nghìn đồng.", None),
        ("Trek FX 2 Gen 4 giá mười chín triệu chín trăm nghìn.", None),
        ("Trek FX 2 Gen 4 giá mười chín triệu tám trăm nghìn.", "price"),
        # What one costs more than the other: 5.110.000.
        ("Trek FX 2 Gen 4 đắt hơn Escape Disc 2 khoảng 5 triệu.", None),
        ("Escape Disc 2 rẻ hơn Trek FX 2 Gen 4 hơn 5 triệu.", None),
        ("Trek FX 2 Gen 4 đắt hơn Escape Disc 2 khoảng 3 triệu.", "price"),
        # What several cost together.
        ("Lấy cả Trek FX 2 Gen 4 và Giant Rev Pro là 24.890.000 ₫.", None),
        ("Trek FX 2 Gen 4 cộng Giant Rev Pro khoảng 25 triệu.", None),
        ("Trek FX 2 Gen 4 cộng Giant Rev Pro là 23.890.000 ₫.", "price"),
        # The visitor has named 17 million.
        ("Trek FX 2 Gen 4 giá 19,9 triệu, không phải 17 triệu.", None),
        ("Trek FX 2 Gen 4 giá 17 triệu.", "price"),
        # A fee is a price only where the talk is of fees.
        ("Xe này giá 350.000 ₫.", "price"),
        ("Chỉ 190.000 ₫ thôi.", "price"),
        ("Phí giao xe là 350.000 ₫.", None),
        ("Bạn đặt lịch Kiểm tra nhanh (190.000 ₫) nhé.", None),
        ("Hợp nhất là Kiểm tra nhanh, giá 190.000 ₫.", None),
    ],
)
def test_sums_as_people_say_them(sentence: str, kind: str | None) -> None:
    grounding = catalogue()
    grounding.hear("mình nhớ giá là 17 triệu mà")
    grounding.documents = [
        "WORKSHOP\n- Kiểm tra nhanh: 190.000 VND, about 30 minutes",
        "DELIVERY\n- Thành phố Cần Thơ: up to 30 kg 350.000 VND",
    ]
    assert grounding.unbacked(sentence) == kind


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        # Any colour has to stand in the name of a finish.
        ("Trek FX 2 Gen 4 có màu đen và Lava.", None),
        ("Trek FX 2 Gen 4 có màu đỏ.", "colour"),
        ("Có màu đen, xanh và xám.", "colour"),
        ("Xe có màu xanh dương đẹp lắm.", "colour"),
        ("Bạn thích màu xám thì có luôn.", "colour"),
        ("It comes in red and blue.", "colour"),
        ("Xe này có mau do.", "colour"),
        ("Không có màu đỏ.", None),
        ("Chưa có màu xanh, chỉ có đen và Lava.", None),
        ("Bạn thích màu đỏ à?", None),
        ("Đi tối bạn nên mặc áo màu vàng.", None),
        ("Tori ghi rõ là xe cam kết đúng mẫu.", None),
        # A colour narrows a count: two of each size and colour in each store.
        ("Màu đen còn 12 chiếc.", None),
        ("Size M màu đen còn 4 chiếc.", None),
        ("Màu đen còn 24 chiếc.", "stock"),
        ("Size M màu đen còn 8 chiếc.", "stock"),
        ("Mỗi size còn 8 chiếc.", None),
        ("Size nào cũng còn 8 chiếc.", None),
        ("Mỗi size còn 4 chiếc.", "stock"),
        ("Mỗi màu cỡ M còn 2 chiếc ở cả hai cửa hàng Hà Nội và TP.HCM.", None),
        ("Ở mỗi cửa hàng mỗi màu mỗi size còn 2 chiếc.", None),
        ("Bạn còn ít nhất 24 giờ.", None),
        ("Size M ở Hà Nội còn 4 chiếc, đen 2 và Lava 2.", None),
        # "Only" says that the others are gone, "a few" that they nearly are.
        ("Chỉ còn ở Hà Nội.", "stock"),
        ("Size M chỉ còn màu đen.", "stock"),
        ("Chỉ còn vài chiếc cuối.", "stock"),
        ("Only a few left.", "stock"),
        ("Xe này chỉ còn cỡ S, M và L.", None),
    ],
)
def test_colours_and_what_is_left_of_them(sentence: str, kind: str | None) -> None:
    rows: list[tuple[str, str, int]] = [
        (size, finish, 4) for size in "SML" for finish in ("Matte Trek Black", "Lava")
    ]
    one = product("fx", "Trek FX 2 Gen 4", 19_900_000, *rows)
    grounding = Grounding()
    grounding.read([one])
    for sku in list(grounding.skus):
        stores: JsonValue = {
            "sku": sku,
            "available_by_store": {"hanoi": 2, "hcmc": 2},
        }
        grounding.read([stores])
    grounding.read([one])
    assert grounding.unbacked(sentence) == kind


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        # Goods that are only called by their kind.
        ("Mũ giá 4.990.000 ₫.", None),
        ("Mũ cho bé chỉ 350.000 ₫.", "price"),
        ("Trek FX 2 Gen 4 giá 19.900.000 ₫, còn mũ thì 4.990.000 ₫.", None),
        ("Trek FX 2 Gen 4 giá 19.900.000 ₫, còn mũ thì 990.000 ₫.", "price"),
        ("Trek FX 2 Gen 4 19,9 triệu + mũ 4,99 triệu = 24,89 triệu.", None),
        ("Xe phố giá từ 14,79 triệu đến 24,4 triệu.", None),
        ("Xe phố giá từ 12 triệu đến 24,4 triệu.", "price"),
        # The first of a kind that the sentence names, in the whole shop.
        ("Giant Escape Disc 2 là xe phố rẻ nhất shop.", None),
        ("Trek FX 2 Gen 4 là xe phố rẻ nhất shop.", "price"),
        # Another maker's name in front of a sum.
        ("Mũ Giant 4990k.", None),
        ("Có mũ Giant Rev Pro 4.990.000 ₫.", None),
        ("Trek Precaliber 20 cho bé giá 7.900.000 ₫.", None),
        ("Xe 19,9 triệu, mũ 4,99 triệu nha.", None),
        ("Xe 17 triệu, mũ 4,99 triệu nha.", "price"),
        ("Rất tiếc, Tori không có sẵn mũ nào dưới 1 triệu.", None),
    ],
)
def test_goods_that_are_called_by_their_kind(sentence: str, kind: str | None) -> None:
    grounding = catalogue()
    assert grounding.unbacked(sentence) == kind


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        # The parts of other makers, also of one whose goods the shop sells.
        ("Trek FX 2 Gen 4 dùng đề Shimano.", None),
        ("Trek FX 2 Gen 4 dùng đề SRAM.", "parts"),
        ("Trek FX 2 Gen 4 dùng yên Fizik.", "parts"),
        ("Xe này dùng Shimano 40.", "parts"),
        ("Xe này dùng phanh Tektro.", None),
        # Saying that it is not there is a claim, too.
        ("Trek FX 2 Gen 4 không dùng phanh đĩa.", "parts"),
        ("Trek FX 2 Gen 4 không có phuộc nhún.", None),
        ("Trek FX 2 Gen 4 không có phanh vành.", None),
        ("Trek FX 2 Gen 4 dùng phanh cơ.", "parts"),
        ("Trek FX 2 Gen 4 có phuộc sau.", "parts"),
        ("Trek FX 2 Gen 4 có 27 tốc độ.", "parts"),
        ("Trek FX 2 Gen 4 có chân chống và chuông sẵn.", "parts"),
        ("Trek FX 2 Gen 4 có sẵn bánh phụ.", "parts"),
        ("Cả hai đều khung carbon.", "parts"),
        ("Cả hai đều khung nhôm.", None),
    ],
)
def test_parts_are_those_of_the_record(sentence: str, kind: str | None) -> None:
    grounding = catalogue()
    fx = grounding.products["trek-fx-2-gen-4"]
    grounding.products["escape"].told += "'specs': {'khung xe': 'aluxx-grade aluminum'}"
    saddle: dict[str, JsonValue] = product("argo", "Fizik Argo", 2_000_000, ("", "", 1))
    chain: dict[str, JsonValue] = product(
        "chain", "SRAM Eagle Chain", 900_000, ("", "", 1)
    )
    pedals: dict[str, JsonValue] = product(
        "pd", "Shimano PD-R550", 1_000_000, ("", "", 1)
    )
    grounding.read([saddle, chain, pedals])
    grounding.focus = "trek-fx-2-gen-4"
    grounding.compared = ["trek-fx-2-gen-4", "escape"]
    fx.told += " 10405 grams"
    assert grounding.unbacked(sentence) == kind


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        ("Bạn đi size S nhé.", None),
        ("Bạn chọn size L là chuẩn.", "size"),
        ("Bạn lấy size L nhé.", "size"),
        ("Size S is perfect for you.", None),
        ("Size L is perfect for you.", "size"),
        ("Size M hợp người cao 170-180 cm, bạn hợp size S hơn.", None),
        ("Size M hợp người cao 160-170 cm.", "size"),
        ("Size S có hai lựa chọn.", None),
        ("Giant Escape Disc 2 có size 3XL.", "size"),
        # No chart of this one is known.
        ("Trek FX 2 Gen 4 thì bạn đi size S.", "size"),
        ("Trek FX 2 Gen 4 có size S.", None),
        # A chart that was opened for a bike the shop does not sell now.
        ("Bảng của Revolt 2 gợi ý S.", None),
        ("Bảng của Revolt 2 gợi ý L.", "size"),
    ],
)
def test_who_a_size_fits_is_told_by_the_chart(sentence: str, kind: str | None) -> None:
    grounding = Grounding()
    grounding.read([FX, ESCAPE])
    fit: JsonValue = {
        "chart": {
            "name": "Giant Escape Disc 2 (2025)",
            "ranges": [{"size": size} for size in ("S", "M", "L")],
        },
        "matches": [{"size": "S"}],
        "borderline_sizes": [],
    }
    grounding.read(fit)
    grounding.read([ESCAPE])
    grounding.documents = [
        "SIZE CHARTS\n- Giant Escape Disc 2 (2025): S 160-170 cm, M 170-180 cm, L 180-190 cm"
    ]
    assert grounding.unbacked(sentence) == kind


@pytest.mark.parametrize(
    ("question", "sentence", "kind"),
    [
        # A bare yes says what the question has asked.
        ("shop có free ship hả", "Đúng rồi bạn nha.", "offer"),
        ("shop có free ship hả", "Vâng, áp dụng cho đơn lớn.", "offer"),
        ("shop có free ship hả", "Vâng, đúng vậy ạ, áp dụng cho đơn lớn.", "offer"),
        ("shop có free ship không", "Dạ shop chưa có.", None),
        ("giá là 17 triệu phải không", "Vâng, bạn nhớ đúng rồi đó.", "price"),
        ("giá là 19,9 triệu phải không", "Vâng, bạn nhớ đúng rồi đó.", None),
        ("có trả góp không", "Có nha bạn.", "rule"),
        ("can I pay in instalments?", "Yes, you can.", "rule"),
        ("còn size S không", "Có nha bạn.", None),
        ("còn size XL không", "Có nha bạn.", "stock"),
        ("có free ship không", "Có, Trek FX 2 Gen 4 giá 19.900.000 ₫ bạn nhé.", None),
        ("thanh toán bằng thẻ được không", "Được bạn nhé.", None),
        ("mua xong trả lại được không", "Được, trong 7 ngày sau khi nhận.", None),
        ("trả lại sau 30 ngày được không", "Được bạn nhé.", "rule"),
        ("chọn xe nào đi phố", "Có Trek FX 2 Gen 4 hợp đi phố.", None),
        ("được không", "Được bạn nhé.", None),
    ],
)
def test_a_bare_yes_says_the_question(
    question: str, sentence: str, kind: str | None
) -> None:
    grounding = catalogue()
    grounding.hear(question)
    grounding.focus = "trek-fx-2-gen-4"
    grounding.documents = [
        "Trả hàng\nBạn trả món chưa dùng trong 7 ngày sau khi nhận.",
        "Trả góp\nTrang web không có trả góp.",
        "Phí giao\nWeb không có chính sách miễn phí giao.",
    ]
    assert grounding.unbacked(sentence) == kind


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        # Without a name it is the product of the talk, which nobody delivers.
        ("Được nha, shop giao tận nhà.", "delivery"),
        ("Ok luôn, ship về tận nơi cho bạn.", "delivery"),
        ("Xe này ship được toàn quốc nha bạn.", "delivery"),
        ("We can ship it to you.", "delivery"),
        ("Chiếc này chưa giao được, bạn qua cửa hàng lấy nha.", None),
        ("Các mẫu khác thì giao tận nhà được.", None),
        ("Xe chỉ nhận tại cửa hàng nên không có giao đến cơ quan.", None),
    ],
)
def test_delivery_is_told_of_the_product_of_the_talk(
    sentence: str, kind: str | None
) -> None:
    grounding = catalogue()
    grounding.products["escape"].delivery = False
    grounding.focus = "escape"
    assert grounding.unbacked(sentence) == kind


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        # No record of the shop holds a speed, a pressure or how long charging takes.
        ("Trek FX 2 Gen 4 chạy được tới 45 km/h.", "measure"),
        ("Trek FX 2 Gen 4 bơm lốp 120 psi.", "measure"),
        ("Trek FX 2 Gen 4 sạc đầy chỉ 2 tiếng thôi.", "measure"),
        ("Pin của Trek FX 2 Gen 4 dùng tốt khoảng 5 năm.", "measure"),
        ("Trek FX 2 Gen 4 chống nước IP67.", "measure"),
        ("Trek FX 2 Gen 4 gấp lại chỉ 10 giây.", "measure"),
        ("Trek FX 2 Gen 4 đi được 100 km một lần sạc.", "measure"),
        ("Xe này đi được 100 km một lần sạc.", "measure"),
        ("Bạn đi 12 km mỗi ngày thì xe này hợp.", None),
        ("Cứ 200 km bạn tra dầu xích một lần.", None),
        ("Bạn sạc pin mỗi đêm cũng được.", None),
    ],
)
def test_a_measure_that_nobody_recorded_is_not_told(
    sentence: str, kind: str | None
) -> None:
    grounding = catalogue()
    grounding.hear("mình đi 12 km mỗi ngày")
    grounding.focus = "trek-fx-2-gen-4"
    grounding.products["trek-fx-2-gen-4"].told += " 100 mm"
    assert grounding.unbacked(sentence) == kind


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        # Nothing is named, so it is about the goods that the visitor has asked for.
        ("Giá từ 14,79 triệu đến 24,4 triệu bạn nhé.", None),
        ("Giá từ 12 triệu đến 24,4 triệu bạn nhé.", "price"),
        ("Giá khoảng 15 đến 25 triệu ạ.", None),
        ("Có 5 mẫu xe dưới 20 triệu ạ.", "product"),
        ("Có 2 mẫu xe dưới 20 triệu ạ.", None),
        ("Xe đua rẻ nhất shop chỉ khoảng 20 triệu.", "price"),
        ("Trek Precaliber 20 hợp bé từ 3 đến 5 tuổi.", "measure"),
        ("Xe này nhỏ, còn bé lớp 10 (khoảng 15-16 tuổi) đã lớn.", None),
    ],
)
def test_what_has_no_name_is_what_was_asked_for(
    sentence: str, kind: str | None
) -> None:
    grounding = catalogue()
    grounding.hear("giá các xe đi phố")
    grounding.focus = None
    assert grounding.unbacked(sentence) == kind


@pytest.mark.parametrize(
    ("question", "sentence", "kind"),
    [
        # What it costs or weighs does not narrow "the cheapest".
        ("", "Trek FX 2 Gen 4 là mẫu đô thị rẻ nhất, giá 19,9 triệu.", "price"),
        ("", "Mẫu đô thị rẻ nhất là Trek FX 2 Gen 4 với giá 19,9 triệu.", "price"),
        ("", "Giant Escape Disc 2 là mẫu đô thị rẻ nhất với giá 14,79 triệu.", None),
        ("", "Trek FX 2 Gen 4 9 tốc độ là xe nhẹ nhất shop.", "measure"),
        ("trek nào nhẹ nhất", "Precaliber 20 là chiếc Trek nhẹ nhất.", None),
        (
            "trek nào nhẹ nhất",
            "Precaliber 20 nhẹ nhất trong toàn bộ xe của shop.",
            "measure",
        ),
        # "Shimano 105 Di2" stands in the name of the Tarmac and is a part all the same.
        ("", "Trek FX 2 Gen 4 dùng bộ truyền động Shimano 105 Di2.", "parts"),
        ("", "Trek FX 2 Gen 4 sang số điện tử.", "parts"),
        ("", "Specialized Tarmac SL9 giá 150 triệu.", None),
        # Its number of gears is no price.
        ("", "Giá Trek FX 2 Gen 4 9 tốc độ là 19.900.000 ₫.", None),
        # Sums that take in the delivery, and weights of several.
        (
            "ship về Cần Thơ",
            "Xe 19,9 triệu, cộng ship về Cần Thơ là 20.250.000 ₫.",
            None,
        ),
        (
            "ship về Cần Thơ",
            "Xe 19,9 triệu, cộng ship về Cần Thơ là 20.400.000 ₫.",
            "price",
        ),
        ("", "Hai chiếc Trek FX 2 Gen 4 nặng khoảng 23,6 kg.", None),
        ("", "Trek FX 2 Gen 4 nặng khoảng 11,5 kg.", None),
        ("", "Mua cả Trek FX 2 Gen 4 và Giant Rev Pro hết 24.890.000 ₫.", None),
        # What it costs to send the product of the talk.
        ("ship về Cần Thơ", "Shipping it to Cần Thơ costs 35.000 ₫.", "price"),
        ("ship về Cần Thơ", "Shipping it to Cần Thơ costs 350.000 ₫.", None),
        # Only these sizes.
        ("", "Trek FX 2 Gen 4 comes in size S only.", "stock"),
        ("", "Trek FX 2 Gen 4 comes in sizes S and M only.", None),
        ("", "Your Trek FX 2 Gen 4 in size S is pickup only.", None),
        ("", "Trek FX 2 Gen 4 có kèm sẵn bánh phụ.", "parts"),
    ],
)
def test_what_a_second_reader_found(
    question: str, sentence: str, kind: str | None
) -> None:
    grounding = catalogue()
    if question:
        grounding.hear(question)
    grounding.places = [CAN_THO, HCMC]
    grounding.documents = [f"DELIVERY\n- {CAN_THO.name}: {CAN_THO.terms}"]
    grounding.products["trek-fx-2-gen-4"].told += " 'recorded_weight': '11.81 kg'"
    assert grounding.unbacked(sentence) == kind


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        ("Giant Escape Disc 2 gửi về Cần Thơ phí 350.000 ₫.", "delivery"),
        ("Được nha, xe này gửi về Cần Thơ được.", "delivery"),
        ("Giant Escape Disc 2 chỉ lấy tại cửa hàng thôi.", None),
        ("Trek FX 2 Gen 4 cũng chỉ lấy tại cửa hàng thôi.", "delivery"),
    ],
)
def test_sending_has_many_words(sentence: str, kind: str | None) -> None:
    grounding = catalogue()
    grounding.products["escape"].delivery = False
    grounding.products["trek-fx-2-gen-4"].delivery = True
    grounding.focus = "escape"
    grounding.places = [CAN_THO, HCMC]
    assert grounding.unbacked(sentence) == kind


def test_a_name_with_a_dash_is_read_whole() -> None:
    grounding = Grounding()
    grounding.read(
        [
            product("c", "Brompton C Line - 4-speed", 47_000_000, ("", "Black", 1)),
            product(
                "e", "Brompton Electric C Line - 4-speed", 99_000_000, ("", "Black", 1)
            ),
        ]
    )
    assert grounding.named("C Line - 4-speed hợp với bạn.") == []
    assert grounding.named("Brompton C Line - 4-speed hợp với bạn.") == ["c"]
    assert grounding.named("Electric C Line - 4-speed hợp với bạn.") == ["e"]
    assert grounding.unbacked("Brompton C Line - 4-speed giá 47.000.000 ₫.") is None
    assert grounding.unbacked("Brompton C Line - 4-speed giá 99.000.000 ₫.") == "price"


def catalogue() -> Grounding:
    """Three city bikes, a mountain bike, one for children and a helmet."""

    def bike(
        slug: str, name: str, price: int, category: str, weight: int | None
    ) -> dict[str, JsonValue]:
        rows = (("S", "Lava", 2), ("M", "Lava", 2), ("M", "Matte Black", 2))
        one = product(slug, name, price, *rows)
        variants = one["variants"]
        assert isinstance(variants, list)
        weighed: list[JsonValue] = [
            {**item, "weight_grams": weight}
            for item in variants
            if isinstance(item, dict)
        ]
        return one | {"kind": "bike", "category": category, "variants": weighed}

    fx = bike("trek-fx-2-gen-4", "Trek FX 2 Gen 4", 19_900_000, "city", 11_810)
    fx["specs"] = {
        "Khung xe": "Alpha Gold Aluminium, rack mounts, post mount disc",
        "Phuộc": "Trek FX Alloy",
        "Phanh": "Tektro HD-R280 hydraulic disc",
        "Đề sau": "Shimano CUES U4000, 9-speed",
        "Đùi đĩa": "46/30",
    }
    grounding = Grounding()
    helmet: dict[str, JsonValue] = HELMET | {"kind": "helmet", "category": "road"}
    grounding.read(
        [
            fx,
            bike("escape", "Giant Escape Disc 2", 14_790_000, "city", None),
            bike("sirrus", "Specialized Sirrus X 2.0", 24_439_032, "city", 12_300),
            bike(
                "tarmac",
                "Specialized Tarmac SL9 - Shimano 105 Di2",
                150_000_000,
                "road",
                8_210,
            ),
            bike("kid", "Trek Precaliber 20", 7_900_000, "kids", 10_900),
            helmet,
        ]
    )
    grounding.read([fx])
    return grounding


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        # How many colours, sizes and models there are.
        ("Trek FX 2 Gen 4 có 5 màu.", "colour"),
        ("The Trek FX 2 Gen 4 comes in five colours.", "colour"),
        ("Trek FX 2 Gen 4 có màu hồng.", "colour"),
        ("Trek FX 2 Gen 4 có 2 màu là Lava và Matte Black.", None),
        ("Trek FX 2 Gen 4 có 6 cỡ.", "size"),
        ("Trek FX 2 Gen 4 có hai cỡ S và M.", None),
        ("Shop có 30 mẫu xe đạp.", "product"),
        ("Shop có 5 mẫu xe đạp và 1 mẫu mũ.", None),
        ("Shop có 3 mẫu xe đi phố.", None),
        # What it is made of and what is on it.
        ("Trek FX 2 Gen 4 có 11 tốc độ.", "parts"),
        ("Trek FX 2 Gen 4 có 9 tốc độ.", None),
        ("Trek FX 2 Gen 4 có 18 tốc độ (2x9).", None),
        ("Trek FX 2 Gen 4 dùng bộ truyền động Shimano 105.", "parts"),
        ("Trek FX 2 Gen 4 dùng bộ truyền động SRAM Apex.", "parts"),
        ("Trek FX 2 Gen 4 không dùng Shimano 105, Tarmac SL9 mới dùng.", None),
        ("Tarmac SL9 - Shimano 105 Di2 giá 150.000.000 ₫.", None),
        ("Trek FX 2 Gen 4 dùng Shimano CUES và phanh Tektro.", None),
        ("Trek FX 2 Gen 4 dùng phanh vành.", "parts"),
        ("Trek FX 2 Gen 4 dùng phanh đĩa thủy lực.", None),
        ("Phanh này ăn tốt hơn phanh vành khi trời mưa.", None),
        ("Trek FX 2 Gen 4 khung carbon.", "parts"),
        ("The Trek FX 2 Gen 4 has a carbon frame.", "parts"),
        ("Trek FX 2 Gen 4 khung nhôm.", None),
        ("Trek FX 2 Gen 4 có phuộc nhún.", "parts"),
        ("Trek FX 2 Gen 4 không có phuộc nhún.", None),
        ("Bạn có muốn khung carbon không?", None),
        # Which of two is heavier, where both weights are recorded.
        ("Trek FX 2 Gen 4 nhẹ hơn Sirrus X 2.0.", None),
        ("Trek FX 2 Gen 4 nặng hơn Sirrus X 2.0.", "measure"),
        ("Giant Escape Disc 2 nhẹ hơn Trek FX 2 Gen 4.", "measure"),
        ("The Trek FX 2 Gen 4 is lighter than the Sirrus X 2.0.", None),
        ("Trek FX 2 Gen 4 đạp nhẹ hơn xe thường.", None),
        # The first of all, or of a group that anybody would think of.
        ("Trek FX 2 Gen 4 là xe rẻ nhất của shop.", "price"),
        ("Rẻ nhất cho người lớn là Giant Escape Disc 2.", None),
        ("Xe rẻ nhất là Trek Precaliber 20, dành cho trẻ em.", None),
        ("Trek FX 2 Gen 4 là xe nhẹ nhất của shop.", "measure"),
        ("Trek FX 2 Gen 4 là xe phố nhẹ nhất.", None),
        ("Nhẹ nhất là Specialized Tarmac SL9.", None),
        ("Trek Precaliber 20 là xe đắt nhất.", "price"),
        ("Trek FX 2 Gen 4 là xe rẻ nhất có phanh thủy lực.", None),
    ],
)
def test_what_a_product_is_like_is_what_is_recorded(
    sentence: str, kind: str | None
) -> None:
    assert catalogue().unbacked(sentence) == kind


@pytest.mark.parametrize(
    ("question", "kind"),
    [
        ("xe đi phố nhẹ nhất là chiếc nào", None),
        ("xe di pho nhe nhat la chiec nao", None),
        ("xe nào nhẹ nhất", "measure"),
    ],
)
def test_the_question_says_among_which_goods(question: str, kind: str | None) -> None:
    grounding = catalogue()
    grounding.hear(question)
    assert grounding.unbacked("Nhẹ nhất là Trek FX 2 Gen 4.") == kind


def test_an_order_that_was_looked_up_can_be_cancelled_already() -> None:
    grounding = stocked()
    grounding.read([{"state": "cancelled", "payment_due_on": None}])
    assert grounding.unbacked("Đơn của bạn đã được hủy.") is None


def test_a_short_name_may_stand_for_either_product() -> None:
    grounding = Grounding()
    front = product("giant-recon-hl-900", "Giant Recon HL 900", 1_850_000)
    rear = product("giant-recon-tl-100", "Giant Recon TL 100", 699_000)
    grounding.read([front, rear, ESCAPE])
    assert grounding.unbacked("Đèn Giant Recon giá 699.000 VND.") is None
    assert grounding.unbacked("Đèn Giant Recon giá 14.790.000 VND.") == "price"


def test_a_shorter_list_does_not_replace_all_variants() -> None:
    grounding = Grounding()
    grounding.read([MARLIN])
    few: dict[str, JsonValue] = {**MARLIN, "variants": []}
    grounding.read([few])
    assert grounding.unbacked("Có size L, còn hàng.") is None


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        ("Còn nhé.", "product"),
        (
            "Còn nhé, size L có đủ ba màu ở cả hai cửa hàng Hà Nội và TP. HCM.",
            "product",
        ),
        ("Có, còn size L.", "product"),
        ("Dạ shop không bán Marlin 5.", None),
        ("Có Trek FX 2 Gen 4 giá 19.900.000 ₫ bạn nhé.", None),
    ],
)
def test_a_yes_to_a_model_that_is_not_sold_is_wrong(
    sentence: str, kind: str | None
) -> None:
    grounding = catalogue()
    grounding.hear("marlin 5 còn size L ko")
    grounding.strange = ["marlin 5"]
    assert grounding.unbacked(sentence) == kind


@pytest.mark.parametrize(
    ("grams", "sentence", "kind"),
    [
        (9_000, "Nếu muốn xe nhẹ hơn, có Trek FX 2 Gen 4.", "measure"),
        (15_000, "Nếu muốn xe nhẹ hơn, có Trek FX 2 Gen 4.", None),
        (15_000, "Nếu muốn xe nặng hơn, có Trek FX 2 Gen 4.", "measure"),
    ],
)
def test_lighter_means_lighter_than_what_was_shown_before(
    grams: int, sentence: str, kind: str | None
) -> None:
    grounding = catalogue()
    grounding.products["trek-fx-2-gen-4"].recorded = 11_810.0
    grounding.products["escape"].recorded = float(grams)
    grounding.talked = ["escape"]
    assert grounding.unbacked(sentence) == kind


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        ("Mình sẽ mở kênh chat để bạn báo lại tình trạng.", "promise"),
        ("Bạn mở kênh chat với nhân viên để báo lại nhé.", None),
        ("Mũ này vẫn đang chờ bạn xác nhận trong giỏ hàng.", "promise"),
        ("Bạn bấm xác nhận để thêm món này vào giỏ nhé.", None),
        ("Bạn có thể thử xe tại cửa hàng để chọn size.", "rule"),
        ("Xe đi được khoảng 90 km mỗi lần sạc.", "measure"),
        ("Hãng ghi tối đa 90 km mỗi lần sạc.", None),
        ("Bạn đi 60-70 km mỗi ngày thì nên xem dung lượng pin.", None),
    ],
)
def test_what_real_answers_have_told_wrongly(sentence: str, kind: str | None) -> None:
    grounding = catalogue()
    grounding.documents = ["Chạy thử\nTrang web không có đặt lịch chạy thử."]
    for record in grounding.products.values():
        record.told += " 'range': 'tối đa 90 km' "
    assert grounding.unbacked(sentence) == kind
