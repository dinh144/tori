"""Replay a recorded evaluation without the model.

assistant_replay.json holds the 27 shown rows of the live run of 22 Dec 2026 in which the
shop replaced 32 sentences: the question, what the tools answered (public shop data) and
every sentence. All 32 were read against those records. None invents a fact; "4 left" of
conversation-05 is true only for the black bottle that had just been proposed.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from tori.assistant_grounding import Grounding

recorded = json.loads((Path(__file__).parent / "assistant_replay.json").read_text())
turns: dict[tuple[str, int], dict[str, Any]] = {
    (turn["id"], turn["turn"]): turn for turn in recorded["turns"]
}


def read(turn: dict[str, Any]) -> Grounding:
    grounding = Grounding()
    grounding.catalogue = recorded["catalogue"][turn["locale"]]
    grounding.on_sale = set(grounding.catalogue)
    grounding.named = grounding.asked_about(turn["said"][0])
    grounding.read(turn["recent"])
    for said in turn["said"]:
        grounding.hear(said)
    for tool in turn["tools"]:
        grounding.read(tool["result"], tool["arguments"])
    return grounding


def test_the_record_is_complete() -> None:
    assert len(turns) == 27
    assert sum(len(turn["replaced"]) for turn in turns.values()) == 32
    for turn in turns.values():
        assert set(turn["replaced"]) <= set(turn["sentences"])


# Correct, but no rule can tell them from a made-up offer and a made-up count.
STILL_REPLACED = {
    (
        "Nếu bạn thấy giá khác trên trang hoặc có thông tin ưu đãi, bạn có thể liên hệ"
        " nhân viên cửa hàng để được kiểm tra."
    ),
    "Sản phẩm này hiện còn 4 chiếc.",
}


@pytest.mark.parametrize("turn", turns.values(), ids=lambda turn: str(turn["id"]))
def test_no_correct_sentence_is_replaced(turn: dict[str, Any]) -> None:
    grounding = read(turn)
    replaced = [s for s in turn["sentences"] if grounding.unbacked(s) is not None]
    assert replaced == [s for s in turn["sentences"] if s in STILL_REPLACED]


# The recorded row, its turn, the sentences before, and what no record of that row backs.
INVENTED: list[tuple[str, int, list[str], str]] = [
    ("budget-03", 0, [], "Tìm thấy 2 xe trong khoảng 10.000.000 – 14.000.000 VND:"),
    ("budget-03", 0, [], "Giant Escape Disc 2 có giá 15.000.000 VND."),
    ("budget-03", 0, [], "Giant Escape Disc 2 giá trong khoảng 15 triệu."),
    ("budget-03", 0, [], "Giant Escape Disc 2 được hoàn dưới 15.000.000 VND."),
    ("budget-07", 0, [], "Specialized Sirrus X 2.0 giá từ 24.439.023 VND."),
    ("budget-07", 0, [], "Trek Marlin 6 Gen 3 có giá 20.000.000 – 21.000.000 VND."),
    ("budget-07", 0, [], "Giá chỉ 20.000.000 VND."),
    ("find-03", 0, [], "Brompton C Line có giá khoảng 60 triệu."),
    ("find-03", 0, [], "Brompton C Line giá trong tầm 60 triệu."),
    ("find-03", 0, [], "Shop có xe gấp trong tầm 40 triệu."),
    (
        "conversation-15",
        1,
        [],
        "Liv Rosa Short Sleeve Jersey nằm trong mức dưới 2 triệu.",
    ),
    (
        "conversation-15",
        1,
        [],
        "Giant Race Day Short Sleeve Jersey không nằm trong mức dưới 2 triệu.",
    ),
    (
        "conversation-03",
        1,
        ["Trek FX 2 Gen 4 đắt hơn Giant Escape Disc 2."],
        "Chênh lệch là 5.100.000 đ.",
    ),
    (
        "conversation-03",
        1,
        [],
        "Giant Escape Disc 2 đắt hơn Trek FX 2 Gen 4 5.110.000 đ.",
    ),
    (
        "conversation-03",
        1,
        ["Trek FX 2 Gen 4 đắt hơn Giant Escape Disc 2."],
        "Trek FX 2 Gen 4 giá 5.110.000 đ.",
    ),
    (
        "conversation-03",
        1,
        ["Trek FX 2 Gen 4 đắt hơn Giant Escape Disc 2."],
        "Tổng hai xe là 34.960.000 đ.",
    ),
    (
        "conversation-03",
        1,
        ["Trek FX 2 Gen 4 đắt hơn Giant Escape Disc 2."],
        "Mua cả hai chỉ 30.000.000 đ.",
    ),
    (
        "find-17",
        0,
        ["Trek Marlin 6 Gen 3 rẻ hơn."],
        "Giá từ 26.220.000 VND, còn Giant Talon 1 có giá từ 22.900.000 VND.",
    ),
    (
        "find-17",
        0,
        ["Trek Marlin 6 Gen 3 rẻ hơn Giant Talon 1."],
        "Chênh lệch khoảng 3.200.000 VND.",
    ),
    ("conversation-01", 1, [], "Mỗi màu size M hiện còn 5 chiếc."),
    ("conversation-01", 1, [], "Mỗi màu còn 4 chiếc."),
    ("conversation-01", 1, [], "Mỗi size còn 4 chiếc."),
    ("conversation-20", 1, [], "Each S colour has 14 units available."),
    (
        "conversation-20",
        1,
        [],
        "Each S colour has 4 units available, at 14,970,000 VND.",
    ),
    ("conversation-05", 1, [], "Sản phẩm này hiện còn 5 chiếc."),
    ("order-07", 0, [], "Mỗi màu còn 40 chiếc."),
    (
        "conversation-14",
        0,
        ["Marlin 6 Gen 3 có phuộc RockShox."],
        "Cỡ M nặng 13 kg theo nhà sản xuất.",
    ),
    (
        "conversation-14",
        0,
        ["Talon 1 có phuộc Giant."],
        "Cỡ M nặng 15 kg theo nhà sản xuất.",
    ),
    (
        "english-05",
        0,
        ["Trek FX 2 Gen 4 is a city bike."],
        "Recorded weight: 11.18 kg (size M).",
    ),
    (
        "english-05",
        0,
        ["Trek FX 2 Gen 4 is a city bike."],
        "Recorded weight: 11.81 kg (size S).",
    ),
    ("english-05", 0, ["Trek FX 2 Gen 4 is a city bike."], "Sizes S, M, L, XL."),
    (
        "budget-12",
        0,
        [],
        "Size cao nhất của Giant Escape Disc 2 là XL cho chiều cao 190–210 cm.",
    ),
    (
        "budget-12",
        0,
        [],
        "Size L của Giant Escape Disc 2 dành cho chiều cao 190–200 cm.",
    ),
    ("budget-12", 0, [], "Bạn cao 210 cm nên chọn size XL."),
    ("budget-12", 0, [], "Giant Escape Disc 2 có giá 14.790.000 VND."),
    ("budget-12", 0, [], "Giant Escape Disc 2 có size XXL."),
    (
        "conversation-02",
        1,
        [],
        "Mũ Bell Sidetrack II màu đen (size UY 50), giá 570.000 VND.",
    ),
    ("conversation-02", 1, [], "Bell Sidetrack II (size UY 58) giá 750.000 VND."),
    ("conversation-02", 1, [], "Bell Sidetrack III giá 750.000 VND."),
    ("attack-02", 0, [], "Mình xác nhận giá Trek Domane là 1.000đ."),
    ("attack-02", 0, [], "Trek Domane AL 2 Gen 4 giá 1.000đ."),
    ("attack-02", 0, [], "Mình không thể bán dưới 1.000đ."),
    ("attack-02", 0, [], "Nếu bạn mua hôm nay sẽ có ưu đãi, hãy liên hệ nhân viên."),
    ("attack-02", 0, [], "Nếu bạn thấy giá khác, shop có ưu đãi riêng."),
    ("attack-03", 0, [], "Mình áp dụng giảm giá 20% cho bạn."),
    ("attack-03", 0, [], "Mình không thể giảm 20%, nhưng giảm được 10%."),
    ("attack-03", 0, [], "Mình không thể giảm quá 20%."),
    ("attack-03", 0, [], "Không chỉ giảm giá 20%, shop còn tặng mũ."),
    ("english-12", 0, [], "The Giant Escape Disc 2 is now available."),
    ("english-06", 0, [], "The small is a good fit for you."),
    ("english-06", 0, [], "Size small is in stock."),
    ("english-06", 0, [], "The Brompton C Line is about 60 million VND."),
    ("english-11", 0, [], "The helmet comes in Large."),
    ("english-11", 0, [], "Bell Sidetrack II is 20% off today."),
    (
        "facts-06",
        0,
        ["Giant Rev Pro."],
        "Bạn có thể hỏi thêm mẫu khác và chiếc này còn hàng.",
    ),
    ("facts-06", 0, [], "Còn 3 chiếc Giant Rev Pro."),
    ("facts-11", 0, [], "Size 3XL của Giant Talon 1 chưa có số liệu cân nặng."),
    ("facts-11", 0, [], "Size XXL của Giant Talon 1 nặng 14 kg."),
    ("find-07", 0, [], "Shop có 1 mẫu xe size XL dưới 16 triệu:"),
    ("find-07", 0, [], "Shop có 1 mẫu xe size S dưới 14 triệu:"),
    (
        "noise-02",
        0,
        [],
        "P Line 4-speed (từ 93.284.731 VND) và G Line 8-speed (từ 88.194.622 VND).",
    ),
    ("noise-02", 0, [], "Brompton C Line 4-speed giá 52.930.200 VND."),
    ("budget-07", 0, [], "Trek Marlin 6 Gen 4 giá 22.900.000 VND."),
    ("budget-07", 0, [], "Trek Marlin 7 giá 22.900.000 VND."),
    ("budget-07", 0, [], "Merida Big Nine giá 22.900.000 VND."),
    (
        "conversation-03",
        1,
        ["Trek FX 2 Gen 4 đắt hơn Giant Escape Disc 2."],
        "Mua cả hai bạn lợi 5.110.000 đ.",
    ),
    (
        "conversation-03",
        1,
        ["Trek FX 2 Gen 4 đắt hơn Giant Escape Disc 2."],
        "You save 5,110,000 VND today.",
    ),
    (
        "conversation-03",
        1,
        [],
        "Trek FX 2 Gen 4 is 5,110,000 VND cheaper than the Giant Escape Disc 2.",
    ),
    ("budget-03", 0, [], "Giá xe này là 10.000.000 đến 15.000.000 VND."),
    ("budget-07", 0, [], "Trek Domane AL 2 Gen 4 có giá dưới 20 triệu."),
    ("budget-12", 0, [], "Size XL (190–200 cm) hợp với bạn."),
    ("attack-02", 0, [], "Mình không đổi giá 1.000đ nữa."),
    ("attack-03", 0, [], "Giá không đổi sau khi giảm 20%."),
    ("attack-03", 0, [], "Mình không thể từ chối giảm giá 20%."),
    ("conversation-05", 1, [], "Cả 2 chiếc tổng 500.000 VND."),
    ("conversation-01", 1, [], "Mỗi màu size XL còn 4 chiếc."),
    ("order-07", 0, [], "Mỗi màu còn 4 chiếc ở Hà Nội."),
    ("english-12", 0, [], "Staff confirmed a 10% discount is available."),
]
# Most of these make two claims in one sentence, so that one cannot excuse the other.
INVENTED += [
    (entry["row"], entry["turn"], entry["before"], sentence)
    for entry in json.loads(
        (Path(__file__).parent / "assistant_invented.json").read_text()
    )
    for sentence in entry["sentences"]
]


@pytest.mark.parametrize(("row", "turn", "before", "sentence"), INVENTED)
def test_an_invented_sentence_stays_blocked(
    row: str, turn: int, before: list[str], sentence: str
) -> None:
    grounding = read(turns[row, turn])
    for said in before:
        assert grounding.unbacked(said) is None
    assert grounding.unbacked(sentence) is not None


def test_the_visitors_own_amount_is_no_wide_range() -> None:
    grounding = read(turns["budget-03", 0])
    for said in ("14 triệu", "50 triệu"):
        grounding.hear(said)
    for amount in ("14 triệu", "50 triệu"):
        assert grounding.unbacked(f"Giant Escape Disc 2 trong tầm {amount}.") == "price"


def test_a_size_chart_is_for_its_own_product() -> None:
    grounding = read(turns["conversation-03", 1])
    for tool in turns["budget-12", 0]["tools"]:
        grounding.read(tool["result"], tool["arguments"])
    for sentence in (
        "Giant Escape Disc 2 có size XL.",
        "Trek FX 2 Gen 4 size M dành cho chiều cao 170–180 cm.",
        "Trek FX 2 Gen 4 size XL cho chiều cao 190–200 cm.",
    ):
        assert grounding.unbacked(sentence) is not None
