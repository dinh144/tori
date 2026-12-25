"""What sending costs and how long it takes, for the places that a text names."""

import pytest
from pydantic import JsonValue

from tori.assistant_delivery import Place, destinations, sent, wanted_at

CAN_THO = Place(
    "Thành phố Cần Thơ",
    ((2_000, 35_000), (5_000, 60_000), (30_000, 350_000)),
    ("3 days from Thành phố Hồ Chí Minh", "5 days from Hà Nội"),
)
HCMC = Place(
    "Thành phố Hồ Chí Minh",
    ((2_000, 20_000), (5_000, 30_000), (30_000, 150_000)),
    ("1 days from Thành phố Hồ Chí Minh", "5 days from Hà Nội"),
)
GIA_LAI = Place("Tỉnh Gia Lai", CAN_THO.bands, CAN_THO.days)


@pytest.mark.parametrize(
    ("text", "names"),
    [
        ("ship về Cần Thơ bao nhiêu", [CAN_THO]),
        ("ship ve can tho bao nhieu", [CAN_THO]),
        ("Delivery to Can Tho costs 350,000 ₫.", [CAN_THO]),
        ("giao ở sài gòn mấy ngày", [HCMC]),
        ("giao trong TP.HCM", [HCMC]),
        # Sent from there, and not to there.
        ("Giao từ Thành phố Hồ Chí Minh về Cần Thơ mất 3 ngày.", [CAN_THO]),
        ("gửi từ cửa hàng Sài Gòn về Gia Lai", [GIA_LAI]),
        # "Giá lại" has the letters of a province, but not its accents.
        ("Bạn xem giá lại ở bước Kiểm tra đơn.", []),
        ("ship về Paris", []),
    ],
)
def test_the_places_that_a_text_sends_to(text: str, names: list[Place]) -> None:
    assert destinations(text, [CAN_THO, HCMC, GIA_LAI]) == names


@pytest.mark.parametrize(
    ("said", "names"),
    [
        (["ship về Cần Thơ bao nhiêu"], [CAN_THO]),
        # The newest message first: one names the place, and one the sending.
        (["còn sài gòn thì sao", "phí giao về Cần Thơ bao nhiêu"], [HCMC]),
        (["phi ship bao nhieu", "minh o can tho"], [CAN_THO]),
        (["xe này còn ở Sài Gòn không"], []),
        (["cảm ơn", "ok", "ship về Cần Thơ bao nhiêu"], []),
    ],
)
def test_where_the_talk_wants_something_sent(
    said: list[str], names: list[Place]
) -> None:
    assert wanted_at(said, [CAN_THO, HCMC, GIA_LAI]) == names


def test_the_fee_goes_by_the_weight_of_the_product() -> None:
    def goods(name: str, *grams: int, delivery: bool = True) -> dict[str, JsonValue]:
        variants: list[JsonValue] = [{"weight_grams": one or None} for one in grams]
        return {"name": name, "delivery": delivery, "variants": variants}

    told = sent(
        CAN_THO,
        [
            goods("Trek FX 2 Gen 4", 11_810),
            goods("Bell Sidetrack II", 300, 2_100),
            goods("Giant Escape Disc 2", 0, delivery=False),
            goods("Tandem", 31_000),
        ],
    )
    assert told["to"] == "Thành phố Cần Thơ"
    assert "up to 5 kg 60.000 VND" in str(told["terms"])
    assert "3 days from Thành phố Hồ Chí Minh" in str(told["terms"])
    assert told["fee_for_one"] == {
        "Trek FX 2 Gen 4": "350.000 VND",
        "Bell Sidetrack II": "35.000 VND - 60.000 VND",
        "Giant Escape Disc 2": "pickup only",
        "Tandem": "too heavy, pickup only",
    }


def test_a_fee_of_nothing_is_not_a_missing_fee() -> None:
    place = Place("Cần Thơ", ((10_000, 0), (30_000, 50_000)), ())
    variants: list[JsonValue] = [{"weight_grams": one} for one in (500, 20_000, 40_000)]
    told = sent(place, [{"name": "Đèn", "delivery": True, "variants": variants}])
    assert told["fee_for_one"] == {"Đèn": "0 VND - 50.000 VND"}
