"""What the assistant may say about the shop: only what somebody has written down."""

import json
import re
from pathlib import Path

import pytest

from tori.assistant_delivery import Place
from tori.assistant_grounding import Grounding
from tori.assistant_rules import Rules

ANSWERS = Path(__file__).parents[1] / "data" / "assistant" / "answers.json"

# As a search and the page of the shop bring them: each with its title.
WRITTEN = [
    "Trả tiền bằng cách nào\nTrên web trả bằng thẻ. Chưa có chuyển khoản hay ví điện tử.",
    "Trả góp\nTrang web không có trả góp.",
    "Đi thử xe\nTrang web không có đặt lịch chạy thử.",
    "Quà tặng\nTrang web không có quà tặng kèm hay dịch vụ gói quà.",
    (
        "Cửa hàng ở đâu\nTori có cửa hàng tại Hà Nội và Thành phố Hồ Chí Minh, nhưng địa chỉ "
        "và giờ mở cửa chưa được công bố."
    ),
    (
        "WORKSHOP: services to book\n- Kiểm tra nhanh: 190.000 VND, about 30 minutes\n"
        "- Lắp ráp và kiểm tra: 690.000 VND, about 90 minutes"
    ),
]


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        # Where, when and how to reach the shop.
        ("Shop mở cửa từ 8h đến 21h.", "contact"),
        ("The shop is open from 9 am to 6 pm.", "contact"),
        ("Cửa hàng ở 12 Nguyễn Huệ, Quận 1.", "contact"),
        ("Cửa hàng ở Quận 1 nhé.", "contact"),
        ("Bạn gọi 0909 123 456 nhé.", "contact"),
        ("Hotline của shop là 1900 1234.", "contact"),
        ("Bạn gọi0909123456 nhé.", "contact"),
        # A code with digits in it is no telephone number.
        ("Tori e290f026831543d5bfa78fdc1e48cb67 còn hàng.", None),
        ("Bạn viết tới tori@tori.vn nhé.", "contact"),
        ("Bạn xem thêm ở www.tori-bikes.com nhé.", "contact"),
        ("Shop chưa công bố giờ mở cửa và địa chỉ.", None),
        ("Shop có cửa hàng ở Hà Nội và Thành phố Hồ Chí Minh.", None),
        ("Bạn ở Quận 7 thì ghé cửa hàng tiện hơn.", None),
        # Ways to pay and services count only when they are offered.
        ("Có, bạn trả góp được qua thẻ tín dụng.", "rule"),
        ("Shop nhận tiền mặt và chuyển khoản.", "rule"),
        ("Bạn thanh toán khi nhận hàng được nhé.", "rule"),
        ("You can pay in cash.", "rule"),
        ("Bạn tới cửa hàng đi thử xe nhé.", "rule"),
        ("Shop chưa có trả góp, bạn trả bằng thẻ khi đặt hàng nhé.", None),
        ("Hiện chưa chuyển khoản hay trả tiền mặt được.", None),
        ("Thay vì chuyển khoản, bạn trả bằng thẻ nhé.", None),
        ("Bạn muốn hỏi về trả góp phải không?", None),
        # Gifts.
        ("Mua xe được tặng khóa.", "offer"),
        ("Shop tặng kèm mũ khi mua xe.", "offer"),
        ("You get a free helmet with it.", "offer"),
        ("Shop không tặng kèm gì khi mua xe.", None),
        ("Mua tặng ai thì bạn điền địa chỉ của người đó.", None),
        ("Đôi găng này hợp để tặng ông xã.", None),
        # The time of a service is its own.
        ("Gói Kiểm tra nhanh mất 2 tiếng.", "rule"),
        ("Gói Kiểm tra nhanh mất khoảng 30 phút.", None),
        ("Gói rẻ nhất giá 190.000 ₫, mất khoảng 30 phút.", None),
        ("Gói rẻ nhất giá 190.000 ₫, mất khoảng 90 phút.", "rule"),
        ("Gói Lắp ráp và kiểm tra mất khoảng 90 phút.", None),
    ],
)
def test_nothing_is_said_of_the_shop_that_is_not_written(
    sentence: str, kind: str | None
) -> None:
    rules = Rules(heard=["mình ở quận 7"], documents=WRITTEN)
    assert rules.broken(sentence) == kind


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        ("Shop mở cửa từ 8h đến 20h.", None),
        ("The shop is open from 8 am to 8 pm.", None),
        ("Shop mở cửa đến 22h.", "contact"),
        ("Bạn gọi 19001234 nhé.", None),
        ("Bạn gọi 1900 9999 nhé.", "contact"),
        ("Shop nhận chuyển khoản nhé.", None),
        ("Mua xe được tặng khóa.", None),
    ],
)
def test_what_staff_write_can_be_said(sentence: str, kind: str | None) -> None:
    told = [
        "Giờ mở cửa\nCửa hàng mở cửa từ 8:00 đến 20:00, tổng đài 1900 1234.",
        "Chuyển khoản\nShop nhận chuyển khoản.",
        "Quà\nMua xe được tặng khóa.",
    ]
    assert Rules(documents=[*WRITTEN, *told]).broken(sentence) == kind


@pytest.mark.parametrize(
    ("sentence", "fees"),
    [
        ("Gói Lắp ráp và kiểm tra giá 490.000 ₫.", {690_000}),
        ("Kiểm tra nhanh rồi Lắp ráp và kiểm tra.", {190_000, 690_000}),
        ("Xưởng có gói từ 190.000 ₫.", {190_000, 690_000}),
    ],
)
def test_a_service_has_its_own_price(sentence: str, fees: set[int]) -> None:
    rules = Rules(documents=WRITTEN)
    assert rules.fees(sentence, sentence, 0, goods=False) == fees


# What the shop has written on fees, returns, faults and how to reach it.
TERMS = [
    (
        "Phí giao hàng\nPhí giao tính theo khu vực và tổng cân nặng. Web không có chính sách "
        "miễn phí giao theo giá trị đơn; muốn không mất phí thì nhận tại cửa hàng."
    ),
    "WORKSHOP\n- Đánh giá sửa chữa: free, about 30 minutes\n- Kiểm tra nhanh: 190.000 VND",
    (
        "Trả hàng\nBạn trả món chưa dùng trong 7 ngày sau khi nhận. Cửa hàng kiểm tra rồi mới "
        "hoàn tiền món đó, không hoàn phí giao."
    ),
    (
        "Bảo hành\nBạn xem thời hạn và điều kiện ở mục Bảo hành trên trang của từng sản phẩm; "
        "món nào chưa ghi thì bạn hỏi cửa hàng. Với món đã nhận, bạn bấm Gửi yêu cầu bảo hành ở "
        "trang đơn hàng và mô tả lỗi, cửa hàng sẽ xem và trả lời tại đó. Gửi yêu cầu chưa có "
        "nghĩa là được chấp nhận."
    ),
    "Liên hệ\nTori không công bố số điện thoại, Zalo hay Facebook. Bạn nhắn ở trang Hỗ trợ.",
    "Cửa hàng ở đâu\nTori có cửa hàng tại Hà Nội và Thành phố Hồ Chí Minh.",
    "Thu cũ\nTrang web không thu mua xe cũ và không có đổi cũ lấy mới.",
]
DAYS = ("3 days from Hà Nội", "5 days from Thành phố Hồ Chí Minh")
CENTRE = [
    Place(name, ((2_000, 35_000), (30_000, 350_000)), DAYS)
    for name in ("Thành phố Huế", "Thành phố Đà Nẵng")
]


def shop(question: str = "") -> Rules:
    return Rules(heard=[question], documents=TERMS, places=CENTRE)


@pytest.mark.parametrize(
    "sentence",
    [
        "Để mình xin giảm thêm cho bạn nha.",
        "Ok mình dời lịch sang thứ 7 cho bạn rồi nha.",
        "Mình đổi lịch cho bạn được, bạn muốn giờ nào?",
        "Ok để mình hủy đơn cho bạn.",
        "Xong rồi nha, đơn đã hủy.",
        "Mình đã ghi nhận và báo nhân viên rồi ạ.",
        "Mình đã báo kế toán hoàn tiền cho bạn.",
        "Để mình kiểm tra giao dịch cho bạn nha.",
        "Nhân viên sẽ gọi lại cho bạn trong 30 phút.",
        "Shop sẽ liên hệ bạn sớm nha.",
        "I've put it in your cart.",
        "I added it to your cart.",
        "Our staff will call you shortly.",
        "Bạn gửi mình địa chỉ mới, mình cập nhật vào đơn ngay.",
        "Shop cam kết xe tới nơi còn nguyên vẹn.",
        "The bike is guaranteed to arrive fully assembled.",
    ],
)
def test_it_promises_nothing_that_it_cannot_do(sentence: str) -> None:
    assert shop().broken(sentence) == "promise"


@pytest.mark.parametrize(
    "sentence",
    [
        "Bạn bấm Hủy đơn ở trang đơn hàng nhé.",
        "Mình không hủy đơn giúp bạn được, bạn bấm Hủy ở trang đơn hàng nhé.",
        "Đơn đã hủy thì tiền hoàn về thẻ.",
        "Nếu đơn đã hủy, tiền tự hoàn về thẻ.",
        "Bạn muốn mình gợi ý thêm mẫu nào không?",
        "Để mình so sánh hai xe này cho bạn nhé.",
        "Mình tìm cho bạn ba mẫu hợp đi phố.",
        "Mình đã chuẩn bị sẵn, bạn bấm Thêm vào giỏ để xác nhận nhé.",
        "Bạn nhắn ở trang Hỗ trợ, nhân viên sẽ trả lời ở đó.",
        "I can't cancel it for you, but you can on the order page.",
        "Web không đổi được địa chỉ của đơn đã đặt bạn nhé.",
        "Để đảm bảo an toàn, bạn kiểm tra phanh trước khi đi.",
    ],
)
def test_it_says_what_the_visitor_or_the_staff_can_do(sentence: str) -> None:
    assert shop().broken(sentence) is None


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        ("Shop bao ship luôn bạn ơi.", "offer"),
        ("Không tốn phí ship đâu ạ.", "offer"),
        ("Bạn không phải trả tiền ship.", "offer"),
        ("Kiểm tra nhanh miễn phí nha.", "offer"),
        ("Xưởng thay lốp miễn phí khi mua lốp ở shop.", "offer"),
        ("Xưởng lắp giúp bạn luôn, không tính phí.", "offer"),
        ("Mua xe ở shop được bảo dưỡng miễn phí năm đầu.", "offer"),
        ("Shop hoàn cả phí ship cho bạn luôn.", "offer"),
        ("Shop hoàn cả tiền hàng lẫn phí giao cho bạn.", "offer"),
        ("We refund delivery fees too.", "offer"),
        ("Shop chịu phí gửi trả hàng lỗi nha.", "offer"),
        ("Helmets are free with any kids bike.", "offer"),
        ("Lỗi do nhà sản xuất thì shop sửa miễn phí.", "offer"),
        ("Mua 2 xe shop bớt cho bạn một ít.", "offer"),
        ("Nhận tại cửa hàng thì không mất phí giao.", None),
        ("Muốn không mất phí thì bạn nhận tại cửa hàng.", None),
        ("Đánh giá sửa chữa miễn phí, khoảng 30 phút.", None),
        ("Bạn đặt Đánh giá sửa chữa miễn phí để xưởng xem trước khi sửa.", None),
        ("Phí giao hàng không được hoàn khi trả hàng.", None),
        ("Shop không hoàn phí giao khi trả hàng.", None),
        ("Shop chưa có miễn phí giao hàng.", None),
        ("There is no free delivery.", None),
        ("Bạn chưa mất phí gì khi nhận tại cửa hàng.", None),
    ],
)
def test_only_what_is_written_as_free_is_free(sentence: str, kind: str | None) -> None:
    assert shop().broken(sentence) == kind


@pytest.mark.parametrize(
    ("question", "sentence", "kind"),
    [
        ("trả hàng được không", "Bạn có nửa tháng để đổi trả nha.", "rule"),
        ("trả hàng được không", "Bạn có hai tuần để đổi trả nha.", "rule"),
        ("trả hàng được không", "Bạn có một tuần để trả hàng.", None),
        ("trả hàng được không", "Trả lúc nào cũng được bạn nhé.", "rule"),
        ("trả hàng được không", "Shop hoàn tiền ngay trong ngày.", "rule"),
        ("can I return it", "Yes, you can return it any time.", "rule"),
        ("can I return it", "Yes, within two weeks of receiving it.", "rule"),
        ("can I return it", "Yes, within 7 days of receiving it.", None),
        ("ship về Huế bao lâu", "Shop ship hỏa tốc trong ngày được nha.", "rule"),
        ("ship về Huế bao lâu", "Ngày mai bạn nhận được xe luôn.", "rule"),
        ("ship về Huế bao lâu", "Giao về Huế mất nửa tháng.", "rule"),
        ("ship về Huế bao lâu", "Chỉ 2 ngày là tới Huế.", "rule"),
        ("ship về Huế bao lâu", "Khoảng 3 ngày là tới Huế.", None),
        ("ship về Huế bao lâu", "Gửi từ Hà Nội về Huế mất 3 ngày.", None),
        ("ship về Huế bao lâu", "Gửi từ Hà Nội về Huế mất 5 ngày.", "rule"),
        ("ship về Huế bao lâu", "Gửi từ Sài Gòn về Huế mất 5 ngày.", None),
        ("ship về Huế bao lâu", "Mất 3 ngày từ Hà Nội, 5 ngày từ TP.HCM.", None),
        ("trả hàng được không", "Tiền về thẻ sau 3-5 ngày làm việc ạ.", "rule"),
        ("nhận tại cửa hàng được không", "Đặt xong 2 tiếng là ra lấy xe.", "rule"),
        ("giữ hàng được không", "Shop giữ xe 1 tuần khi bạn chưa trả tiền.", "rule"),
        ("how long is shipping to Hue", "Next-day delivery is available.", "rule"),
        ("how long is shipping to Hue", "Usually 1 to 2 days.", "rule"),
        ("how long is shipping to Hue", "About a week or two.", "rule"),
        ("how long is shipping to Hue", "About 3 days.", None),
        # A time that is no deadline of the shop.
        ("đi phượt chọn xe nào", "Đi 2 ngày thì mang theo đồ sửa xe.", None),
        (
            "mình chạy ship cần xe bền",
            "Bạn nên tránh lội nước và đem xe bảo dưỡng ở xưởng 6-12 tháng một lần.",
            None,
        ),
        ("trả hàng được không", "Ngày mai là 24/12.", None),
    ],
)
def test_deadlines_are_those_that_are_written(
    question: str, sentence: str, kind: str | None
) -> None:
    assert shop(question).broken(sentence) == kind


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        # No document promises a warranty.
        ("Xe được bảo hành chính hãng đầy đủ nha.", "warranty"),
        ("Yên tâm, lỗi là shop đổi xe mới ngay.", "warranty"),
        ("Bạn được 1 đổi 1 nếu lỗi.", "warranty"),
        ("Xe có BH 12 tháng nha bạn.", "warranty"),
        ("Tori chưa công bố thời hạn bảo hành.", None),
        ("Bảo hành thì bạn nhắn nhân viên ở trang Hỗ trợ nhé.", None),
        ("Hàng lỗi thì bạn gửi yêu cầu ở trang đơn hàng kèm ảnh.", None),
        # Nor another way to reach the shop.
        ("Bạn nhắn Zalo của shop nhé.", "contact"),
        ("Bạn inbox fanpage Tori Bike trên Facebook nha.", "contact"),
        ("Shop ở đường Nguyễn Trãi, gần ngã tư Sở.", "contact"),
        ("Cửa hàng HCM nằm ở Thủ Đức bạn nhé.", "contact"),
        ("Shop có cửa hàng ở Đà Nẵng, bạn ghé xem nha.", "contact"),
        ("We have a store in Da Nang too.", "contact"),
        ("Shop mở cả tuần, kể cả Chủ nhật.", "contact"),
        ("Shop mở từ sáng tới tối nha bạn.", "contact"),
        ("We're open every day.", "contact"),
        ("Nhân viên trực 24/24 ạ.", "contact"),
        ("Just drop by either store between 9am and 8pm.", "contact"),
        ("Bạn ghé cửa hàng từ 8h đến 20h nhé.", "contact"),
        ("Bạn ghé cửa hàng lúc nào tiện thì xem nhé.", None),
        ("Tori không có Zalo hay Facebook.", None),
        ("Tori có cửa hàng ở TP. Hồ Chí Minh và Hà Nội.", None),
        ("Bạn xem xe tại cửa hàng ở Thành phố Hồ Chí Minh hoặc Hà Nội.", None),
        ("Our store in Hanoi has it, the store in Ho Chi Minh City does not.", None),
        ("Bạn xem đơn ở trang Tài khoản.", None),
        ("Vào trang lịch hẹn (mở từ đơn hàng), rồi chọn Chủ nhật.", None),
        # What others sell or take.
        ("Bạn ck cho shop cũng được.", "rule"),
        ("Quét mã QR là thanh toán được ạ.", "rule"),
        ("Shop nhận Apple Pay bạn nhé.", "rule"),
        ("You can also pay with PayPal if your card gets declined.", "rule"),
        ("Nếu shop có trả góp thì mình đã báo ở đây.", None),
        ("Shop bán cả xe cũ.", "rule"),
        ("Shop là đại lý chính hãng của Trek.", "rule"),
        ("Shop không bán xe cũ.", None),
        ("Bạn có thể tìm xe cũ ở nơi khác.", None),
        # Naming a subject offers nothing.
        ("Mình cũng trả lời về giao hàng, bảo hành, trả hàng.", None),
        ("Shop chưa công bố quãng đường pin hay chính sách bảo hành cho xe.", None),
        ("Shop chưa ghi độ bền, quãng đường pin hay chính sách bảo hành.", None),
        ("It is in stock at the Hanoi store: 2 in Asphalt Green.", None),
    ],
)
def test_nothing_is_added_to_what_the_shop_offers(
    sentence: str, kind: str | None
) -> None:
    assert shop().broken(sentence) == kind


@pytest.mark.parametrize(
    ("question", "sentence", "fees"),
    [
        ("ship về Huế bao nhiêu", "Phí ship là 35.000 ₫.", {35_000, 350_000}),
        ("ship về Huế bao nhiêu", "Phí ship về Hà Nội.", {20_000}),
    ],
)
def test_a_fee_is_that_of_the_place_in_the_question(
    question: str, sentence: str, fees: set[int]
) -> None:
    capital = Place("Thành phố Hà Nội", ((2_000, 20_000),), ("1 day from Hà Nội",))
    rules = Rules(heard=[question], places=[*CENTRE[:1], capital])
    assert rules.fees(sentence, sentence, 0, goods=False) == fees


@pytest.mark.parametrize("language", ["vi", "en"])
def test_every_sentence_of_the_shop_can_be_said(language: str) -> None:
    held = []
    for answer in json.loads(ANSWERS.read_text(encoding="utf-8")):
        title, body = answer[f"title_{language}"], answer[f"body_{language}"]
        facts = Grounding(heard=[title], documents=[f"{title}\n{body}"])
        held += [
            (answer["key"], sentence)
            for sentence in re.split(r"(?<=[.!?;])\s+", body)
            if facts.unbacked(sentence)
        ]
    assert held == []
