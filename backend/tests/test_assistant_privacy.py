import json
import unicodedata
from itertools import product
from time import process_time

import pytest

from tori.assistant_privacy import model_text, shows_contact
from tori.demo import catalogue_path

# The text the model must see. None: exactly what the visitor typed.
ORDINARY: dict[str, str | None] = {
    "xe đạp đi làm tầm 15tr": "xe đạp đi làm tầm 15.000.000 VND",
    "mũ bảo hiểm 1tr2 có không shop": "mũ bảo hiểm 1.200.000 VND có không shop",
    "tầm 1tr5 mua được gì": "tầm 1.500.000 VND mua được gì",
    "Tìm xe 10-15 triệu cho nữ": "Tìm xe 10.000.000 VND - 15.000.000 VND cho nữ",
    "ngân sách 15000000 thì mua xe nào": "ngân sách 15.000.000 VND thì mua xe nào",
    "cao 1m7 đi size nào": "cao 170 cm đi size nào",
    "em 1.73m thì mua size S hay M": "em 173 cm thì mua size S hay M",
    "vợ mình cao 1,6 m": "vợ mình cao 160 cm",
    "Mình cao 1m65 nặng 60kg, chọn khung nào?": "Mình cao 165 cm nặng 60kg, chọn khung nào?",
    "2 triệu rưỡi mua được khóa nào": "2.500.000 VND mua được khóa nào",
    "tam 20 trieu co xe dua ko": "tam 20.000.000 VND co xe dua ko",
    "15 củ đổ lại có xe gấp không": "15.000.000 VND đổ lại có xe gấp không",
    "Phanh kêu cót két khi trời mưa": None,
    "lốp 700c x 28 còn hàng không?": None,
    "Có xe nào dưới 15 triệu không?": None,
    "Xe này 14.790.000đ có giảm giá không?": None,
    "Specialized Sirrus X 2.0 (24.439.032 ₫) có size M": None,
    "xe size 54 đường trường còn không": None,
    "So sánh Trek Domane AL 2 Gen 4 với Giant Defy Advanced 2": None,
    "size 54 Trek Domane còn ở Hà Nội không?": None,
    "đơn 500k có được miễn phí giao hàng không?": None,
    "Đơn hàng của mình tới đâu rồi?": None,
    "Địa chỉ nhận hàng ở đâu, có gần quận 1 không?": None,
    "Shop có 2 mũ bảo hiểm cho trẻ 5 tuổi không?": None,
    "Pin xe điện đi được 80-100 km mỗi lần sạc à?": None,
    "đèn 1000 lumen, pin 10000 mAh giá sao": None,
    "Xích 12 tốc độ có vừa líp 11 tốc độ không?": None,
    "Muốn đổi yên vì đau lưng sau 3 tiếng đạp": None,
    "đi phượt Đà Lạt với vợ thì thuê hay mua": None,
    "What's the difference between city and gravel bikes?": None,
    "Is a 28 inch street bike OK for a 6'1\" rider?": None,
    "Can I pick it up on 24/12 at 10:30?": None,
    "I need the cheapest helmet, size M (57-61 cm), please": None,
}

PRIVATE = {
    "Gọi mình số 0912345678 nhé": "0912345678",
    "SĐT 091 234 5678": "091 234 5678",
    "sđt: 0912.345.678 gọi buổi tối": "0912.345.678",
    "call +84 912 345 678": "912 345 678",
    "số bàn (028) 3822 1234": "3822 1234",
    "không chín một hai ba bốn năm sáu bảy tám": "chín một hai",
    "Zalo 0912\u200b345\u200b678": "678",
    "gửi vào ngoc.nguyen@example.test": "ngoc",
    "mail ngoc.nguyen at gmail dot com": "nguyen",
    "kiểm tra 9b046c47-d238-456c-b8bc-bb92fbadd425": "9b046c47",
    "đơn TR-1001 của tôi đâu": "1001",
    "mã đơn hàng: AB12CD34": "AB12CD34",
    "order #558120 status": "558120",
    "giao tới 56B Nguyễn Du": "Nguyễn Du",
    "nhà ở 12/5 lê lợi, quận 1": "lê lợi",
    "hẻm 45/3 đường Cách Mạng Tháng Tám": "Cách Mạng",
    "ship to 12 Baker Street": "Baker",
    "Địa chỉ của mình là chung cư Sao Mai, tầng 8, Thủ Đức": "Sao Mai",
    "CCCD 079123456789": "079123456789",
    "thẻ 4111 1111 1111 1111 trả góp": "1111",
}


def test_ordinary_questions_keep_every_word_and_amount() -> None:
    assert len(ORDINARY) == 33
    assert {question: model_text(question) for question in ORDINARY} == {
        question: expected or question for question, expected in ORDINARY.items()
    }


def test_private_samples_are_removed() -> None:
    assert len(PRIVATE) == 20
    for message, secret in PRIVATE.items():
        filtered = model_text(message)
        assert secret not in filtered and "[private]" in filtered, message


@pytest.mark.parametrize(
    ("message", "secret"),
    [
        ("alice at example dot com", "alice"),
        ("mail alice dot tran at example dot com nhé", "alice"),
        ("ngoc a còng congty chấm vn", "ngoc"),
        ("gửi alice (at) example.org", "alice"),
        ("write to a@163.com", "163"),
        ("zalo của mình @ngoc_1998", "ngoc_1998"),
        ("+1 (415) 555-0123", "555"),
        ("Call +1.212.555.0123", "+1.212.555.0123"),
        ("call (415) 555-0123", "555"),
        ("whatsapp +44 20 7946 0958", "7946"),
        ("0044-20-7946-0958", "7946"),
        ("STK 123456000", "123456000"),
        ("stk vietcombank của mình là 123456000", "123456000"),
        ("số tài khoản: 0071 0001 23456", "23456"),
        ("my account number is 123456000", "123456000"),
        ("chuyển vào tài khoản 19876543", "19876543"),
        ("CMND 123456000", "123456000"),
        ("passport no. B1234567", "1234567"),
        ("mã số thuế 0312345678", "0312345678"),
        ("12 Main St", "Main"),
        ("ship to 1600 Oak Hill Rd, thanks", "Oak"),
        ("deliver to 12 main st please", "main"),
        ("giao 25 Thảo Điền, quận 2", "Thảo Điền"),
    ],
)
def test_reported_private_forms_are_removed(message: str, secret: str) -> None:
    filtered = model_text(message)
    assert secret not in filtered and "[private]" in filtered
    assert model_text(filtered) == filtered


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        # A number over two lines, as two messages of one person come here.
        ("0912\n345 678", "[private]"),
        ("sđt 0912 345\n678\n2 cái nhé", "sđt [private]\n2 cái nhé"),
        ("+84 912\r\n345.678", "[private]"),
        ("(028) 3822\n1234 gọi giúp", "[private] gọi giúp"),
        ("0912345678\n2 cái xe", "[private]\n2 cái xe"),
        # House number and street, typed quickly.
        ("45 le loi quan 1", "[private] quan 1"),
        ("giao 45 lê lợi nhé", "giao [private] nhé"),
        ("GIAO 45 LE LOI", "GIAO [private]"),
        ("giao toi 12b tran hung dao, q5", "giao toi [private], q5"),
        ("nha 102 nguyen trai nha shop", "nha [private] nha shop"),
        ("nha 7 nguyen thi minh khai", "nha [private]"),
        ("45 Hai Bà Trưng", "[private]"),
        ("số 9 hai bà trưng", "số [private]"),
        ("300 cach mang thang 8", "[private]"),
        ("12 duong le van sy", "[private]"),
        ("33 đường số 7", "[private]"),
        ("8 bui thi xuan", "[private]"),
        ("56 ly nam de ha noi", "[private] ha noi"),
        ("21 phan ke binh, ha noi", "[private], ha noi"),
        ("ship ve hem 45/3/2", "ship ve [private]"),
        ("45\nlê lợi", "[private]"),
        ("0912 345 678 Nguyen Van An", "[private] Nguyen Van An"),
        # Ordinary talk of a bike shop.
        ("mua 3 vo xe o quan 7", None),
        ("size 0\n15.000.000 VND co xe nao", None),
        ("cao 170\n60 kg", None),
        ("0 đồng\n9 xe", None),
        ("xe size 54 duong truong o ha noi", None),
        ("xe 54 đường trường, quận 7 còn không", None),
        ("mua 2 nguyên chiếc, 1 nguyen ban", None),
        ("tam 2 ba trieu thoi", None),
        ("co 2 ly do, ha noi con hang khong", None),
        ("size 54 dang con o ha noi", None),
        ("2 pho mai", None),
        ("28 đường phố hay 32 đường đất", None),
        ("mua 2 do bao ho quan 1", None),
        ("Le Loi co cua hang khong", None),
    ],
)
def test_split_numbers_and_quickly_typed_addresses(
    message: str, expected: str | None
) -> None:
    assert model_text(message) == (expected or message)
    assert model_text(model_text(message)) == model_text(message)


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        # One pattern takes a part of what another finds: all of it goes.
        ("gọi 0912 345 - 678 Nguyen Van An", "gọi [private] Nguyen Van An"),
        ("0912 345  678 Nguyễn Văn An", "[private]"),
        ("0912 345 - 678 nguyen trai", "[private]"),
        ("45 Nguyễn Bỉnh Khiêm", "[private]"),
        ("45 Lê Lợi Phường Bến Thành Quận 1", "[private] 1"),
        ("số nhà 12 Nguyễn Chí Thanh Phường Láng Thượng", "[private]"),
        ("12b tran hung dao, q5", "[private], q5"),
        # Listed streets, and any after a person when a district or city follows.
        ("45 nguyen binh khiem", "[private]"),
        ("45 Nguyen Van Troi", "[private]"),
        ("45 huynh thuc khang nhe", "[private] nhe"),
        ("45 nguyễn văn tố nhé", "[private] nhé"),
        ("9 nguyen sy sach, ha noi", "[private], ha noi"),
        ("9 duong pham the hien quan 8", "[private] quan 8"),
        ("36 tây sơn", "[private]"),
    ],
)
def test_what_the_patterns_find_together_goes(message: str, expected: str) -> None:
    assert model_text(message) == expected
    assert model_text(expected) == expected


@pytest.mark.parametrize(
    "message",
    [
        "khung size 54 nguyên khối không",
        "xe đời 2021 nguyên zin",
        "mua 1 nguyên cặp bánh",
        "giao 2 phần quà tới quận 7",
        "xe 700 đường số 2",
        "2 tay sơn đen",
        # The same words, also without accents, beside other numbers.
        "xe size 52 nguyên zin còn không",
        "khung 54 nguyen khoi con hang khong",
        "khung 54 nguyen khoi ha noi con khong",
        "xe doi 2022 nguyen zin gia sao",
        "mua 2 nguyên bộ phanh đĩa",
        "2 nguyen cap vo 700c",
        "líp 11 nguyên bản Shimano",
        "size 56 sơn đen nhám còn không",
        "đổi 2 tay lái sơn đỏ",
        "2 tay son den gia sao",
        "3 phần mềm chỉnh số cho xe điện",
        "ship 2 phan qua toi quan 7",
        "xe 3 phần carbon, Hà Nội còn không",
        "lốp 700 đường nhựa hay đường đất",
        "xe size 54 duong dang con hang",
    ],
)
def test_bike_words_beside_a_number_stay(message: str) -> None:
    assert model_text(message) == message


@pytest.mark.parametrize("message", [*ORDINARY, *PRIVATE])
def test_filtering_stored_text_again_changes_nothing(message: str) -> None:
    once = model_text(message)
    assert model_text(once) == once


@pytest.mark.parametrize(
    "message",
    [
        "xe bánh 24 do Giant sản xuất",
        "mua 3 võ xe ở quận 7",
        "cho 2 lý do nên mua",
        "địa chỉ nhận xe ở đâu, 2 cửa hàng giống nhau không?",
        "2 củ sạc cho xe điện",
        "1 triệu 2 cái được không",
        "giá 15.000.000 - 20.000.000 thì có gì",
        "đèn dưới 1.200.000 đồng, sạc 0-100 trong 3 giờ",
        "lốp 700x28C @80psi",
        "bơm 700x28C@5.5bar được không",
        "tyres 28C @ 80 psi",
        "look at tori dot vn",
        "is it available at example.com",
        "look at size 54. Me too",
        "Trả góp cần CCCD không, xe 14.790.000đ?",
        "thẻ quà tặng 1.500.000 VND",
        "tăng thêm +1.500.000 VND",
        "mua 2 Giant Control Mini Road",
        "2 Trek Road bikes",
        "size 54 Trek Domane, quận 7 còn không",
        "cửa hàng số 2 Hà Nội",
        "TORI-GIANT-ESCAPE-DISC-2-4",
    ],
)
def test_near_misses_pass(message: str) -> None:
    assert model_text(message) == message


def test_announced_name_goes_but_the_request_stays() -> None:
    assert (
        model_text("tên mình là Nguyễn Ngọc Xuyến, cần xe dưới 15tr")
        == "[private], cần xe dưới 15.000.000 VND"
    )
    assert model_text("mình tên ngọc cần mua mũ") == "[private] cần mua mũ"


def test_catalogue_text_and_skus_pass() -> None:
    for item in json.loads(catalogue_path.read_text()):
        for text in (
            f"{item['brand']} {item['name']}",
            f"Còn TORI-{item['id'].upper()}-3 không?",
            *item["description"].values(),
        ):
            plain = unicodedata.normalize("NFKC", text).strip()
            assert model_text(text) == plain


def test_long_gaps_take_no_time() -> None:
    chat = "\n".join(start + " " * 2000 for start in ("84", "(", "1", "0") * 5)
    started = process_time()
    model_text(chat)
    assert process_time() - started < 0.25


def test_no_run_of_signs_takes_the_square_of_its_length() -> None:
    starts = (
        *("", "84", "0", "(", "1", "12 a", "stk vcb", "mã đơn", "một", "a at"),
        *("hẻm 1", "45 lê lợi", "45 Lê Lợi", "địa chỉ", "địa chỉ của"),
    )
    runs = (
        *(" ", ".", "(", "[", "-", "/", "1", "0", "a", "@", "\n", " .", "( ", "là "),
        *("1/", "a.", "1 ", "một ", "a dot ", "1 Le "),
    )
    slow = []
    for start, run in product(starts, runs):
        text = (start + run * 6000)[:6000]
        started = process_time()
        model_text(text)
        shows_contact(text)
        # About 0.03 s; the square would be a second or more.
        if (took := process_time() - started) > 0.4:
            slow.append((start, run, round(took, 2)))
    assert not slow
