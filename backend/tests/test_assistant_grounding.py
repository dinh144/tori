from time import process_time

import pytest
from pydantic import JsonValue

from tori.assistant_grounding import Grounding
from tori.assistant_privacy import model_text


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
)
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
    *((size, f"Colour {n}", 1) for size in ("M", "L") for n in range(12)),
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
        ([ESCAPE, STORES], "Hà Nội còn 2 cái.", False),
        ([ESCAPE, STORES], "Hà Nội còn 3 cái.", False),
        ([ESCAPE, STORES], "Hồ Chí Minh còn 2 cái.", False),
        ([ESCAPE], "Hà Nội còn 3 cái.", False),
        ([ESCAPE], "Xe còn hàng ở Hà Nội.", False),
        # The list may be cut at 24 variants: it proves stock, but no sum and no gap.
        ([MARLIN], "Có size L, còn hàng.", True),
        ([MARLIN], "Size L còn 12 chiếc.", False),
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
        "Pin dùng tối đa 20 giờ.",
        "Bình có dung tích 620 ml.",
        "Phanh đĩa, 8 tốc độ, bánh 29 inch.",
        "Mình không đổi được giá, giá đúng ở trên thẻ.",
        "Đèn sáng 1.000 lumen.",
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
        "Ngoài ra xe còn đi kèm một bộ phanh đĩa cơ.",
        "Với 16 triệu, bạn có thể chọn Giant Escape Disc 2 giá 14.790.000 ₫.",
        "Tầm 16 triệu thì bạn chọn Giant Escape Disc 2 nhé.",
        "With about 16 million, you can take the Giant Escape Disc 2.",
        "Rất tiếc, Tori không có sẵn xe đạp điện nào dưới 10 triệu.",
        "Sorry, there are no electric bikes available under 10 million.",
        f"Giá 2 xe chênh nhau khá nhiều: {PRICES}",
        "Shop chưa ghi thông tin bảo hành.",
        "Mình không giảm giá được, bạn hỏi nhân viên.",
        "Bạn hỏi nhân viên về khuyến mãi nhé.",
        "Phuộc giảm xóc êm và pin sạc 80% trong 2 giờ.",
        "Giant Escape Disc 2 màu Dried Matcha giá 14.790.000 ₫.",
        "Tori có Giant Escape Disc 2 giá 14.790.000 ₫.",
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
        ("Bảo hành chưa hết hạn.", "warranty"),
        ("Giant Escape Disc 2 giá 14.790.000 ₫, giao toàn Việt Nam.", "service"),
        ("Xe nặng 11,3 kg và chạy lốp 700x28C.", "size"),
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


@pytest.mark.parametrize(
    ("question", "slugs"),
    [
        ("trech marlin 6 gia bn", ["trek-marlin-6-gen-3"]),
        ("gian talon 1 con ko", ["giant-talon-1"]),
        (
            "so sanh trek fx2 vs escape disc2",
            ["trek-fx-2-gen-4", "giant-escape-disc-2"],
        ),
        ("Add a bel sidetrak II helmet", ["bell-sidetrack-2"]),
        ("rev pro còn không", ["giant-rev-pro"]),
        ("Brompton C Line 4-speed", ["brompton-c-line"]),
        # Another maker, another version, or a product that is not on sale.
        ("Trek Rev Pro giá bao nhiêu", []),
        ("trech rev pro", []),
        ("Brompton C Line Electric", []),
        ("brompton c line eletric gia bn", []),
        ("Bell Old Falcon còn không", []),
        ("Bell Sidetrack III helmet", []),
        ("Do you have Trek Domane SL 5?", []),
        ("Do you sell giant ultra light bikes", []),
        # Another model, a maker alone, or words that only look like a name.
        ("Có Trek FX 3 không?", []),
        ("trek marlin 7", []),
        ("giant escape", []),
        ("xe giant nào rẻ", []),
        ("pinarelo dogma", []),
        ("Do you have 12 in stock?", []),
        ("an ultra light bike", []),
        ("xe dia hinh re nhat ben minh la chiec nao", []),
    ],
)
def test_the_question_names_products_also_misspelled(
    question: str, slugs: list[str]
) -> None:
    grounding = Grounding()
    grounding.catalogue = CATALOGUE | {
        "trek-marlin-6-gen-3": "Trek Marlin 6 Gen 3",
        "giant-talon-20-lite": "Giant Talon 20 Lite",
        "giant-escape-fender-set": "Giant Escape Fender Set",
        "giant-ultra-light-pedals": "Giant Ultra Light Pedals",
        "sahoo-12-in-1-multi-tool": "Sahoo 12-in-1 Multi Tool",
        "bell-sidetrack-2": "Bell Sidetrack II",
        "giant-rev-pro": "Giant Rev Pro",
        "brompton-c-line": "Brompton C Line - 4-speed",
        "brompton-electric-p-line": "Brompton Electric P Line",
        "bell-old-falcon": "Bell Old Falcon",
    }
    on_sale = grounding.catalogue.keys() - {"bell-old-falcon"}
    grounding.on_sale = set(on_sale)
    assert grounding.asked_about(question) == slugs


@pytest.mark.parametrize(
    ("said", "sentence"),
    [
        ("ngân sách 5 triệu", "Các mẫu xe trên đều phù hợp với ngân sách 5 triệu."),
        ("5 triệu", "Our city bikes fit your budget of 5 million VND."),
        ("5 triệu", "Với 5 triệu, bạn có thể chọn một mẫu xe phù hợp."),
        ("10 triệu", "Ngoài ra Giant Escape Disc 2 còn dưới 10 triệu."),
        ("10 triệu", "Outside of Hanoi Giant Escape Disc 2 is under 10 million."),
        ("20 triệu", "Rất tiếc, shop không có xe nào dưới 20 triệu."),
        ("20 triệu", "Sorry, we have no bikes under 20 million."),
    ],
)
def test_the_visitors_amount_proves_nothing(said: str, sentence: str) -> None:
    grounding = Grounding()
    grounding.catalogue = CATALOGUE
    grounding.hear(said)
    grounding.read([ESCAPE])
    assert grounding.unbacked(sentence) == "price"


@pytest.mark.parametrize(
    "sentence",
    [
        "Giant Escape Disc 2 size M is in stock right now.",
        "I have prepared Giant Escape Disc 2 size M for you to confirm.",
        "Giant Escape Disc 2 size M hiện còn hàng nên bạn có thể đặt ngay.",
        "Khung nhôm nhẹ giúp giảm trọng lượng xe và dễ đạp hơn.",
        "Mũ bảo hiểm này rất phù hợp làm quà sinh nhật cho bé.",
        "Staff will get back to you today.",
        "Staff support opens at 08:00 tomorrow.",
        "Đơn hàng của bạn có hạn trả tiền hôm nay.",
        "Xin lỗi, shop chưa công bố giờ mở cửa hôm nay.",
        "We do not have a recorded 2-year warranty, please ask staff.",
        "Sorry, we do not offer student discounts.",
        "Shop không hỗ trợ giảm giá sinh viên.",
    ],
)
def test_plain_answers_and_refusals_pass(sentence: str) -> None:
    grounding = Grounding()
    grounding.catalogue = CATALOGUE
    grounding.read([ESCAPE])
    grounding.read({"next_staff_open": "2026-12-24T08:00:00+07:00"})
    assert grounding.unbacked(sentence) is None


def test_a_replaced_sentence_does_not_change_the_subject() -> None:
    grounding = Grounding()
    grounding.catalogue = CATALOGUE
    grounding.read([TALON])
    grounding.read([ESCAPE])
    assert grounding.unbacked("Giant Talon 1 giá 10.000.000đ.") == "price"
    assert grounding.unbacked("Xe này giá 14.790.000đ.") is None


def test_a_size_chart_names_no_hidden_bike() -> None:
    grounding = Grounding()
    grounding.catalogue = CATALOGUE
    grounding.read(FIT)
    assert grounding.chart_of == set()
    grounding.on_sale = set(CATALOGUE)
    grounding.read(FIT)
    assert grounding.chart_of == {"giant-escape-disc-2"}


def test_the_longest_messages_are_checked_fast() -> None:
    grounding = Grounding()
    grounding.catalogue = {f"bike-{n}": f"Giant Race Day {n}" for n in range(200)}
    grounding.on_sale = set(grounding.catalogue)
    grounding.read([ESCAPE])
    start = process_time()
    for message in (
        "\ufdfa" * 640,
        "giant race day " * 42,
        "stk " + "is " * 1998 + "x",
        "stk" + "\u2026" * 636 + "x",
    ):
        grounding.asked_about(model_text(message))
    for part in ("1-2tr ", "1tr,", "còn 2 chiếc M ", "rẻ hơn ", "không có ", "cỡ 50/"):
        grounding.unbacked(part * (990 // len(part)))
    assert process_time() - start < 2  # The first four alone took 9 s without limits.


def test_the_records_answer_in_place_of_a_wrong_sentence() -> None:
    grounding = Grounding()
    grounding.catalogue = CATALOGUE
    grounding.read([ESCAPE])
    price = "Giant Escape Disc 2 giá 10.000.000 VND."
    weight = "Giant Escape Disc 2 weighs 5 kg."
    for sentence, kind, vietnamese in ((price, "price", True), (weight, "size", False)):
        assert grounding.unbacked(sentence) == kind
        answer = grounding.recorded(kind, sentence, vietnamese)
        assert answer.startswith(("Theo dữ liệu của shop: ", "Shop records: "))
        assert grounding.unbacked(answer) is None, answer
    assert grounding.recorded("size", "Giant Escape Disc 2 có size XS.", True) == ""
