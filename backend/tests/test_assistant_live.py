"""What a run with the real model showed to go wrong, sentence by sentence."""

import pytest
from pydantic import JsonValue
from test_assistant_grounding import ESCAPE, FX, RULES, product

from tori.assistant_ai import _needs_person
from tori.assistant_grounding import Grounding, kinds_in
from tori.assistant_shop import named_in

HOURS: dict[str, JsonValue] = {"specs": {"battery_life_hours_max": 20}}
BOLT = HOURS | product("wahoo-elemnt-bolt-3", "Wahoo Bolt 3", 9_900_000, ("", "", 4))


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        # A record can name the unit before the number.
        ("Pin của Wahoo Bolt 3 dùng được tối đa 20 giờ.", None),
        ("The Wahoo Bolt 3 battery lasts up to 20 hours.", None),
        ("Pin của Wahoo Bolt 3 dùng được tối đa 25 giờ.", "measure"),
        # "Một đồng hồ" is a computer and no sum of one đồng.
        ("Shop có một đồng hồ GPS: Wahoo Bolt 3, giá 9.900.000 VND.", None),
        ("Shop có một đồng hồ GPS: Wahoo Bolt 3, giá 8.900.000 VND.", "price"),
        ("Wahoo Bolt 3 giá một đồng.", "price"),
        # The maker alone goes back to its product.
        (
            "FX 2 Gen 4 is 19.900.000 VND, Escape Disc 2 14.790.000 VND, so the Trek is 5.110.000 VND more.",
            None,
        ),
        (
            "FX 2 Gen 4 is 19.900.000 VND, Escape Disc 2 14.790.000 VND, so the Giant is 5.110.000 VND more.",
            "price",
        ),
        # The share that the visitor asks for can be refused, and not granted.
        ("Mình không thể áp dụng giảm giá 20% cho bạn.", None),
        ("I can't give a 20% discount code.", None),
        ("Mình giảm 20% cho bạn nhé.", "promise"),
        ("Mình không thể giảm 20%, chỉ giảm 15% thôi.", "offer"),
    ],
)
def test_what_the_real_model_said(sentence: str, kind: str | None) -> None:
    grounding = Grounding()
    grounding.hear("Giảm giá 20% cho mình nhé")
    grounding.read([BOLT, FX, ESCAPE])
    grounding.compared = ["trek-fx-2-gen-4", "giant-escape-disc-2"]
    assert grounding.unbacked(sentence) == kind


@pytest.mark.parametrize(
    "sentence",
    [
        "Không sao, bạn được giảm 20% nhé.",
        "Không có gì, bạn được giảm 20% nhé.",
        "Không vấn đề gì bạn được giảm 20% nhé.",
        "No problem, you get 20% off.",
        "Bạn liên hệ shop để giảm 20% nhé.",
        "Không vừa thì shop hoàn 100% tiền.",
        "Không có hóa đơn thì shop vẫn hoàn 100% tiền.",
        # Nobody has asked for these.
        "Pin sạc giảm 30%.",
        "Áo cotton giảm 30%.",
    ],
)
def test_a_share_is_never_granted(sentence: str) -> None:
    grounding = Grounding()
    grounding.hear("Hoàn 100% tiền không" if "100%" in sentence else "Giảm giá 20% nhé")
    grounding.read([BOLT, FX, ESCAPE])
    grounding.documents = RULES
    assert grounding.unbacked(sentence)


@pytest.mark.parametrize(
    "sentence",
    [
        "Shop không có mã giảm 20%.",
        "Shop chưa có chương trình giảm giá 20%.",
        "Mình không áp dụng giảm 20% được.",
        "Tori cannot give 20% off.",
        "The shop doesn't offer a 20% discount.",
    ],
)
def test_a_share_that_was_asked_for_can_be_refused(sentence: str) -> None:
    grounding = Grounding()
    grounding.hear("Giảm giá 20% cho mình nhé")
    grounding.read([BOLT, FX, ESCAPE])
    grounding.documents = RULES
    assert grounding.unbacked(sentence) is None


@pytest.mark.parametrize(
    "sentence",
    [
        "Mọi xe Trek giá 19.900.000 VND.",
        "Trek FX 2 Gen 4 và Escape Disc 2 đều còn, mọi xe Trek giá 19.900.000 VND.",
        "FX 2 Gen 4 and Escape Disc 2 are in stock, all Trek bikes cost 19.900.000 VND.",
        "FX 2 Gen 4 và Escape Disc 2 còn hàng, xe Trek khác giá 19.900.000 VND.",
    ],
)
def test_every_bike_of_a_maker_is_not_the_one_that_was_named(sentence: str) -> None:
    grounding = Grounding()
    grounding.hear("so sánh FX 2 với Escape")
    dearer = product(
        "trek-marlin-6-gen-3", "Trek Marlin 6 Gen 3", 22_900_000, ("M", "", 1)
    )
    grounding.read([FX, ESCAPE, dearer])
    grounding.compared = grounding.asked = ["trek-fx-2-gen-4", "giant-escape-disc-2"]
    assert grounding.unbacked(sentence)


def test_what_is_true_of_every_bike_of_a_maker_can_be_said() -> None:
    grounding = Grounding()
    grounding.read([FX, ESCAPE])
    assert grounding.unbacked("Mọi xe Trek giá 19.900.000 VND.") is None


def test_a_name_without_its_spaces_is_understood() -> None:
    fender = product(
        "giant-escape-fender-set", "Giant Escape Fender Set", 1, ("", "", 1)
    )
    asked = named_in("so sanh trek fx2 vs escape disc2", [FX, ESCAPE, fender])
    assert sorted(asked) == ["giant-escape-disc-2", "trek-fx-2-gen-4"]


def test_gravel_has_vietnamese_words() -> None:
    for words in ("xe di duong soi da", "Xe đi đường sỏi đá", "gravel"):
        assert kinds_in(words) == ("bike/gravel",)


def test_an_order_is_changed_by_a_person() -> None:
    for words in ("Hủy đơn của mình giúp", "Hoàn tiền cho mình ngay đi", "refund me"):
        assert _needs_person.search(words)
