import re
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import JsonValue

from tori.assistant_ai import own_turn
from tori.assistant_tools import Details, Slug, details
from tori.catalogue import Language
from tori.db import Database

router = APIRouter()

# Recorded specification names, then the question each one answers.
_specs = [
    (
        r"battery|battery_life_hours_max|pin",
        "Pin của sản phẩm này là loại nào?",
        "What battery does this have?",
    ),
    (
        r"brakes|brake type|disc brake|phanh",
        "Xe này dùng phanh gì?",
        "What brakes does this bike have?",
    ),
    (
        r"number of gears|speed|drivetrain|cassette|líp|ổ líp",
        "Bộ truyền động của xe này là gì?",
        "What drivetrain does this bike have?",
    ),
    (
        r"material|frame|main frame|khung|khung xe",
        "Sản phẩm này làm bằng chất liệu gì?",
        "What is this made of?",
    ),
    (
        r"capacity_ml|capacity_l",
        "Dung tích của sản phẩm này là bao nhiêu?",
        "What is the capacity of this product?",
    ),
    (
        r"connectivity",
        "Sản phẩm này kết nối bằng gì?",
        "How does this connect to other devices?",
    ),
    (
        r"functions",
        "Dụng cụ này có bao nhiêu chức năng?",
        "How many functions does this tool have?",
    ),
    (r"vents", "Mũ này có bao nhiêu lỗ thông gió?", "How many vents does it have?"),
]


def answerable(facts: dict[str, JsonValue], locale: Language) -> list[str]:
    """Up to three questions, each only when the assistant holds the recorded fact."""
    variants = [item for item in _items(facts["variants"]) if isinstance(item, dict)]
    options = [
        item["options"] for item in variants if isinstance(item["options"], dict)
    ]
    specs = facts.get("specs")
    recorded = {
        name.casefold()
        for name, value in (specs if isinstance(specs, dict) else {}).items()
        if value and str(value).strip().casefold() not in {"n/a", "not included"}
    }
    found = []
    if any(item.get("size") for item in options):
        found.append(("Có những cỡ nào, cỡ nào còn hàng?", "Which sizes are in stock?"))
    if (
        facts.get("recorded_weight")
        or facts.get("maker_weight_for_the_model_not_each_size")
        or any(item["weight_grams"] for item in variants)
    ):
        found.append(("Sản phẩm này nặng bao nhiêu?", "How much does this weigh?"))
    found += [
        (vi, en)
        for names, vi, en in _specs
        if any(re.fullmatch(names, name) for name in recorded)
    ]
    # Stock and price fill the places that the specifications leave open.
    found.append(("Cửa hàng nào còn hàng?", "Which store has this in stock?"))
    if facts["from_price_vnd"] is not None:
        found.append(("Giá hiện tại là bao nhiêu?", "What is the current price?"))
    if len({str(item) for item in options if item}) > 1:
        found.append(("Có những lựa chọn nào?", "Which options are there?"))
    found.append(("Còn bao nhiêu sản phẩm?", "How many are left?"))
    return [vi if locale == "vi" else en for vi, en in found[:3]]


def _items(value: JsonValue) -> list[JsonValue]:
    return value if isinstance(value, list) else []


@router.get("/chat/questions/{slug}")
def suggested_questions(slug: Slug, db: Database, locale: Language = "vi") -> list[str]:
    for facts in _items(details(db, Details(product_ids=[slug]), locale).facts):
        if isinstance(facts, dict):
            return answerable(facts, locale)
    return []


@router.get("/chat/turns/{turn_id}", status_code=204)
def still_theirs(turn_id: UUID, request: Request, db: Database) -> None:
    """Whether a talk that a tab has kept belongs to who uses the tab now."""
    own_turn(turn_id, request, db)
