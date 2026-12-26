"""What the assistant reads about the shop, on the catalogue that the site is seeded with."""

import json
from collections.abc import Iterator
from typing import cast

import pytest
import test_checkout
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from tori.assistant_shop import (
    Goods,
    at_a_glance,
    briefly,
    for_money,
    goods,
    in_budget,
    named_in,
    not_sold,
    of_a_kind,
    of_a_maker,
    page,
    pointed_at,
    price_difference,
    sizes_for,
)
from tori.db import database_engine
from tori.demo import catalogue_path, seed_demo
from tori.models import Product, Service, Variant

pytestmark = test_checkout.pytestmark


@pytest.fixture(scope="module")
def shop() -> Iterator[tuple[Session, list[Goods]]]:
    with Session(database_engine()) as db:
        seed_demo(db)
        slugs = [row["id"] for row in json.loads(catalogue_path.read_bytes())]
        # Products that other tests have left behind are not part of this shop.
        strangers = update(Product).where(Product.slug.not_in(slugs))
        db.execute(strangers.values(lifecycle="archived"))
        yield db, goods(db, "vi")
        db.rollback()


def test_every_product_on_sale_is_on_the_page(
    shop: tuple[Session, list[Goods]],
) -> None:
    db, every = shop
    told = page(db, "vi").text
    active = set(db.scalars(select(Product.slug).where(Product.lifecycle == "active")))
    assert {one["slug"] for one in every} == active
    assert all(f"- {slug} | " in told for slug in active)
    # Room for the talk and the found answers is left under the limit of one request.
    assert len(told.encode()) < 30_000


def test_the_page_follows_the_price_and_the_stock(
    shop: tuple[Session, list[Goods]],
) -> None:
    db, _ = shop
    (sku, price) = db.execute(
        select(Variant.sku, Variant.price_vnd)
        .join(Product)
        .where(Product.slug == "giant-talon-1")
    ).first() or ("", 0)
    with db.begin_nested() as step:
        db.execute(update(Variant).where(Variant.sku == sku).values(price_vnd=123_000))
        told = page(db, "vi").text
        assert "| Giant Talon 1 | bike/mtb | 123.000 VND" in told
        step.rollback()
    assert price and "| 123.000 VND" not in page(db, "vi").text


def test_prices_of_products_are_not_among_the_fees(
    shop: tuple[Session, list[Goods]],
) -> None:
    terms = "\n".join(page(shop[0], "vi").documents)
    assert "490.000 VND, about 75 minutes" in terms
    assert "14.790.000" not in terms


def test_comparisons_are_worked_out_before_the_model_reads(
    shop: tuple[Session, list[Goods]],
) -> None:
    told = "\n".join(at_a_glance(shop[1]))
    assert "for adults, cheapest first: Giant Escape Disc 2 14.790.000 VND" in told
    assert "for children, cheapest first: Trek Precaliber 20" in told
    assert "dearest: Specialized Diverge 4 Pro LTD" in told
    assert "lightest by recorded weight: Specialized Diverge 4 Pro LTD" in told
    assert "by battery: Canyon Strive:ON CFR 750 Wh, Canyon Precede:ON" in told


def test_a_budget_brings_what_it_can_buy(shop: tuple[Session, list[Goods]]) -> None:
    def told(words: str, amount: int) -> dict[str, list[str]]:
        found = in_budget(for_money(words, shop[1], []), shop[1], amount)
        return {
            key: [str(one) for one in value]
            for key, value in found.items()
            if isinstance(value, list)
        }

    some = told("tầm 20 triệu", 20_000_000)
    assert some["bikes_up_to_it"][0].startswith("Trek FX 2 Gen 4 19.900.000")
    assert some["next_bikes_above_it"][0].startswith("Trek Marlin 6 Gen 3")
    helmets = told("mũ nào dưới 1 triệu", 1_000_000)
    assert [one[:17] for one in helmets["goods_up_to_it"]] == ["Bell Sidetrack II"]
    assert helmets["next_goods_above_it"][0].startswith("Giant Relay Mips")
    electric = told("xe điện dưới 10 triệu", 10_000_000)
    assert electric["bikes_up_to_it"] == []
    assert electric["next_bikes_above_it"][0].startswith("Canyon Precede")
    # Too little for a bike, and maybe not meant for one.
    for words in ("quà dưới 500k cho bạn hay đạp xe", "có 500k mua xe được ko"):
        few = told(words, 500_000)
        assert few["bikes_up_to_it"] == []
        assert few["next_bikes_above_it"][0].startswith("Trek Precaliber 20")
        assert few["other_goods_up_to_it"][0].startswith("Jett Alloy Rear Rack")
    assert "other_goods_up_to_it" not in some.keys() | helmets.keys()


def test_a_budget_says_what_is_sold_out(shop: tuple[Session, list[Goods]]) -> None:
    every = [{**one, "available": 0} for one in shop[1]]
    told = in_budget(for_money("tầm 20 triệu", every, []), every, 20_000_000)
    for key in ("bikes_up_to_it", "next_bikes_above_it"):
        listed = told[key]
        assert isinstance(listed, list) and listed
        assert all(str(one).endswith("(sold out)") for one in listed)


def test_a_budget_holds_for_the_goods_that_it_was_named_for(
    shop: tuple[Session, list[Goods]],
) -> None:
    every = shop[1]
    folding, helmets = (of_a_kind(one, every) for one in ("xe gấp", "mũ"))
    assert for_money("tôi có 30 triệu", every, helmets) == []
    now = for_money("tôi có 30 triệu", every, folding)
    assert {one["category"] for one in now} == {"folding"}
    assert for_money("mũ dưới 30 triệu", every, helmets)[0] == helmets[0]


@pytest.mark.parametrize(
    ("question", "names"),
    [
        ("any discount on helmets?", ["Bell Sidetrack II", "Fizik Kudo MIPS"]),
        ("shop có bán khoá xe ko", ["Giant SureLock Flex Combo 8"]),
        ("đèn nào sáng nhất", ["Giant Recon HL 900", "Giant Recon TL 100"]),
        ("cần con xe trợ lực bền", ["Canyon Strive:ON CFR"]),
        ("xe cho bé 7 tuổi", ["Giant Talon 20 Lite"]),
        # Many people write without accents.
        ("xe dia hinh re nhat ben minh la chiec nao", ["Trek Marlin 6 Gen 3"]),
        ("co mu nao duoi 1tr khong", ["Bell Sidetrack II"]),
        ("den truoc nao sang nhat", ["Giant Recon HL 900"]),
        ("tim xe gap de di lam", ["Brompton C Line - 4-speed", "Trek FX 2 Gen 4"]),
        ("xe cho be 7 tuoi", ["Giant Talon 20 Lite"]),
    ],
)
def test_a_question_brings_the_goods_of_its_kind(
    shop: tuple[Session, list[Goods]], question: str, names: list[str]
) -> None:
    found = [one["name"] for one in of_a_kind(question, shop[1])]
    assert set(names) <= set(found) and len(found) <= 12


def test_a_maker_brings_its_goods(shop: tuple[Session, list[Goods]]) -> None:
    found = [str(one["name"]) for one in of_a_maker("con canyon này sao", shop[1])]
    assert len(found) == 5 and all(name.startswith("Canyon ") for name in found)
    assert of_a_maker("xe nào rẻ nhất", shop[1]) == []


@pytest.mark.parametrize(
    ("question", "strange"),
    [
        ("marlin 5 còn size L ko", ["marlin 5"]),
        ("FX 3 giá sao shop", ["FX 3"]),
        ("fx 2 hay fx 3", ["fx 3"]),
        ("talon 1 còn ko", []),
        ("sirrus x 2.0 màu gì", []),
        ("escape 2 size S", []),
        ("giant 2 con này", []),
        ("mua 2 cái mũ", []),
    ],
)
def test_a_model_that_is_not_sold_is_told(
    shop: tuple[Session, list[Goods]], question: str, strange: list[str]
) -> None:
    assert not_sold(question, shop[1]) == strange


@pytest.mark.parametrize(
    "question",
    [
        "ship đến Đà Nẵng bao lâu",
        "mua xong muốn trả lại",
        "ok cảm ơn shop",
        # Words that are goods in other questions: saddles, socks, lights, bags, tyres.
        "yên tâm, mai mình qua lấy",
        "tất cả bao nhiêu tiền",
        "giao den Can Tho mat bao lau",
        "mau den con khong",
        "tui cao 1m7 di co nao",
        "chiec nay va chiec kia khac gi",
    ],
)
def test_a_question_about_no_goods_brings_none(
    shop: tuple[Session, list[Goods]], question: str
) -> None:
    assert of_a_kind(question, shop[1]) == []


def test_a_product_is_told_with_the_stock_of_each_store(
    shop: tuple[Session, list[Goods]],
) -> None:
    (told,) = [one for one in map(briefly, shop[1]) if one["name"] == "Giant Talon 1"]
    assert told["delivery"] == "delivery or pickup"
    first = cast(list[Goods], told["variants"])[0]
    assert set(first) == {"sku", "price_vnd", "options", "available_by_store"}
    assert set(cast(Goods, first["available_by_store"])) == {"hanoi", "hcmc"}


def test_a_height_brings_the_sizes_of_the_models_on_sale(
    shop: tuple[Session, list[Goods]],
) -> None:
    fits = sizes_for(shop[1], 158)
    assert "Giant Talon 1: XS" in str(fits["fits"]) and "in stock" in str(fits["fits"])
    assert "Giant Escape Disc 2" in str(fits["no_size_of"])
    # Its chart is on /fit, but nobody can buy it here.
    assert "Revolt" not in str(fits["fits"])
    assert "not sold here: XS" in str(fits["for_orientation_only"])
    assert "Giant Escape Disc 2: S or M" in str(sizes_for(shop[1], 170)["fits"])


@pytest.mark.parametrize(
    ("question", "slugs"),
    [
        ("giant escape còn size M không", ["giant-escape-disc-2"]),
        ("so sánh talon 1 với marlin 6", ["giant-talon-1", "trek-marlin-6-gen-3"]),
        ("đèn recon", ["giant-recon-hl-900", "giant-recon-tl-100"]),
        ("xe giant nào rẻ nhất", []),
        ("mấy giờ mở cửa", []),
        # Ordinary words that also stand in the name of a product.
        ("the white one looks nice, got it in M?", []),
        ("can i pay by bank transfer, how long does it take", []),
        ("trek fx 2 còn size M ko", ["trek-fx-2-gen-4"]),
    ],
)
def test_a_question_names_its_products(
    shop: tuple[Session, list[Goods]], question: str, slugs: list[str]
) -> None:
    assert sorted(named_in(question, shop[1])[: len(slugs) or 1]) == sorted(slugs)


def test_what_only_shares_a_word_with_a_full_name_is_not_meant(
    shop: tuple[Session, list[Goods]],
) -> None:
    named = named_in("so với escape disc 2 thì hơn gì", shop[1])
    assert named == ["giant-escape-disc-2"]
    assert "giant-escape-fender-set" in named_in("escape", shop[1])
    both = named_in("escape disc 2 với bộ chắn bùn escape fender set", shop[1])
    assert set(both) == {"giant-escape-disc-2", "giant-escape-fender-set"}


@pytest.mark.parametrize(
    ("question", "means"),
    [
        ("con thứ 2 còn màu gì", "b"),
        ("con thu 2 mau gi", "b"),
        ("cái đầu tiên còn không", "a"),
        ("lấy mẫu thứ ba đi", "c"),
        ("got the last one in red?", "b"),
        ("is the first one in stock", "a"),
        ("thứ 2 shop mở cửa không", None),  # Monday.
        ("lần đầu tiên mình mua xe", None),
        ("xe 2 bánh", None),
    ],
)
def test_an_ordinal_means_a_product_of_the_last_list(
    question: str, means: str | None
) -> None:
    # The newest answer named two products, the one before it three.
    shown = [["a", "b"], ["a", "x", "c"]]
    assert pointed_at(question, shown) == ([means] if means else [])
    assert pointed_at(question, []) == []


@pytest.mark.parametrize(
    ("question", "shown", "here", "means"),
    [
        ("xe này đi làm ổn không", [["a"]], "h", ["h"]),
        ("is this good for commuting", [], "h", ["h"]),
        ("con này còn size M không", [["a"]], None, ["a"]),
        ("con này còn size M không", [["a", "b"]], None, []),
        # Without its page, "it" is what the talk was about.
        ("nó còn size M không", [["a"]], "h", ["a"]),
        ("nó còn size M không", [], "h", ["h"]),
        ("con này với con thứ 2 khác gì", [["a", "b"]], "h", ["h", "b"]),
        ("shop mở cửa mấy giờ", [["a"]], "h", []),
    ],
)
def test_this_one_is_the_open_page_or_the_last_product(
    question: str, shown: list[list[str]], here: str | None, means: list[str]
) -> None:
    assert pointed_at(question, shown, here) == means


def test_the_difference_of_two_prices_is_worked_out(
    shop: tuple[Session, list[Goods]],
) -> None:
    by_slug = {one["slug"]: one for one in shop[1]}
    trek, giant = by_slug["trek-fx-2-gen-4"], by_slug["giant-escape-disc-2"]
    assert price_difference([giant, trek]) == [
        "Trek FX 2 Gen 4 costs 5.110.000 VND more than Giant Escape Disc 2"
    ]
    assert price_difference([giant]) == price_difference([giant, giant]) == []


def test_a_service_that_is_switched_off_is_not_offered(
    shop: tuple[Session, list[Goods]],
) -> None:
    db, _ = shop
    service = db.scalars(select(Service).where(Service.price_vnd > 0)).first()
    assert service is not None and service.name_vi in page(db, "vi").text
    with db.begin_nested() as step:
        service.active = False
        db.flush()
        assert service.name_vi not in page(db, "vi").text
        step.rollback()


def test_free_visits_name_the_page_where_they_are_booked(
    shop: tuple[Session, list[Goods]],
) -> None:
    db, _ = shop
    text = page(db, "en").text
    assert "- Test Ride: free, about 30 minutes, booked on /test-ride\n" in text
    assert (
        "- First-Year Service: free, about 30 minutes, "
        "once for a bike bought here, booked on the order page\n"
    ) in text
    assert "- Quick Check: 190.000 VND, about 30 minutes\n" in text
