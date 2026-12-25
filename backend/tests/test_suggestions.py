"""Add-ons beside the cart and the customer's own block on the home page."""

import secrets
from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import demo_helpers
import pytest
from demo_helpers import run
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from suggestions_eval import Score, scores
from test_abuse_limits import at, open_days
from test_after_sale import switched_off
from test_checkout import origin

from tori import suggestions
from tori.account_mail import demo_activity_domain
from tori.auth import session_cookie, token_hash
from tori.db import database_engine
from tori.main import app
from tori.models import (
    CartLine,
    Checkout,
    HardwareFitEvidence,
    Inventory,
    Order,
    OrderHistory,
    OrderLine,
    OrderUnit,
    Product,
    Quote,
    ReturnClaim,
    Store,
    User,
    Variant,
)
from tori.models import Session as LoginSession
from tori.rates import database_time
from tori.suggestions import Basket, Learned

empty_database = demo_helpers.empty_database
headers = {"Origin": origin}
lock, lights, rack, bag = (
    ("accessory", name) for name in ("lock", "light-set", "rear-rack", "bag")
)


@pytest.fixture
def shop(empty_database: None, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    # Each test sells and looks at once.
    monkeypatch.setattr(suggestions, "keep_seconds", 0.0)
    monkeypatch.setattr(suggestions, "kept", None)
    for command in (("alembic", "upgrade", "head"), ("tori.demo",)):
        code, output = run(*command)
        assert code == 0, output
    yield


def basket(*groups: tuple[str, str], buyer: UUID | None = None) -> Basket:
    return Basket(buyer or uuid4(), {hash(g): g for g in groups}, False)


# The rule ------------------------------------------------------------------


def test_a_pair_needs_three_buyers_a_fair_share_and_more_than_chance() -> None:
    regular = uuid4()
    learned = Learned(
        [basket(lock, lights) for _ in range(3)]
        # One person's habit is not a pattern, and must not show to others.
        + [basket(lock, rack, buyer=regular) for _ in range(9)]
        + [basket(bag) for _ in range(20)]
    )
    assert learned.bought_with([lock]) == [(lights, lock)]
    # Known in both directions, and never a group that is there already.
    assert learned.bought_with([lights]) == [(lock, lights)]
    assert learned.bought_with([lock, lights]) == []
    assert learned.bought_with([bag]) == []
    # In every order either way: buying one says nothing about the other.
    assert Learned([basket(lock, lights) for _ in range(5)]).bought_with([lock]) == []


def test_the_measurement_hides_each_item_once_and_counts_hits() -> None:
    train = [basket(lock, lights) for _ in range(5)] + [basket(bag) for _ in range(9)]
    held_out = [basket(lock, lights), basket(bag)]
    result = scores(
        held_out,
        {
            "pairs": lambda have, _: [
                hash(wanted)
                for wanted, _ in Learned(train).bought_with(list(have.values()))
            ],
            "nothing": lambda have, _: [],
        },
        {hash(group): group for group in (lock, lights, bag)},
    )
    # A single-item order has nothing to hide.
    assert result == {"pairs": Score(2, 2, 2), "nothing": Score(2, 0, 0)}


# The shop ------------------------------------------------------------------


def person(role: str = "customer", domain: str = "example.test") -> tuple[UUID, str]:
    email = f"{uuid4().hex}@{domain}"
    with Session(database_engine()) as db, db.begin():
        # Asked for suggestions from their own things, like most people here.
        user = User(
            email=email,
            role=role,
            email_verified_at=database_time(db),
            personal_home=True,
        )
        db.add(user)
        db.flush()
        return user.id, email


def client(user: UUID | None = None, role: str = "customer") -> TestClient:
    browser = TestClient(app, base_url=origin)
    if user is not None:
        token = secrets.token_urlsafe(32)
        with Session(database_engine()) as db, db.begin():
            db.add(
                LoginSession(
                    token_hash=token_hash(token),
                    user_id=user,
                    role=role,
                    expires_at=database_time(db) + timedelta(days=1),
                )
            )
        browser.cookies.set(session_cookie, token)
    return browser


def variant(db: Session, slug: str) -> Variant:
    return db.scalars(
        select(Variant)
        .join(Product, Product.id == Variant.product_id)
        .where(Product.slug == slug, Variant.price_vnd.is_not(None))
        .order_by(Variant.sku)
    ).first() or pytest.fail(slug)


def bought(
    buyer: tuple[UUID, str], *slugs: str, at: datetime | None = None
) -> tuple[UUID, list[UUID]]:
    """An order the buyer has collected, as the shop records one."""
    with Session(database_engine()) as db, db.begin():
        at = at or database_time(db) - timedelta(days=30)
        store = db.scalars(select(Store.id).order_by(Store.id)).first()
        checkout = Checkout(user_id=buyer[0], is_current=False)
        db.add(checkout)
        db.flush()
        quote = Quote(
            checkout_id=checkout.id, cart_revision=1, expires_at=at, snapshot={}
        )
        db.add(quote)
        db.flush()
        order = Order(
            checkout_id=checkout.id,
            quote_id=quote.id,
            principal=buyer[0],
            request_key=uuid4().hex,
            request_digest="",
            state="kept",
            deadline=at,
            currency="VND",
            total_minor=0,
            snapshot={
                "contact": {"email": buyer[1], "name": "Người Mua Khác"},
                "reserved_at": at.isoformat(),
            },
        )
        db.add(order)
        db.flush()
        units = []
        for slug in slugs:
            item = variant(db, slug)
            line = OrderLine(
                order_id=order.id,
                variant_id=item.id,
                sku=item.sku,
                name=slug,
                size=item.size,
                finish=item.finish,
                options=item.options,
                quantity=1,
                unit_minor=0,
            )
            db.add(line)
            db.flush()
            unit = OrderUnit(
                line_id=line.id,
                ordinal=1,
                source_store_id=store,
                pickup_store_id=store,
                gross_minor=0,
                discount_minor=0,
                net_minor=0,
            )
            db.add(unit)
            db.flush()
            units.append(unit.id)
        db.add(
            OrderHistory(
                order_id=order.id,
                operation="collect",
                actor_id=buyer[0],
                recorded_at=at,
            )
        )
        return order.id, units


def add(browser: TestClient, *slugs: str) -> None:
    cart = browser.get("/api/cart").json()
    for slug in slugs:
        with Session(database_engine()) as db:
            sku = variant(db, slug).sku
        done = browser.put(
            f"/api/cart/lines/{sku}",
            headers=headers,
            json={
                "checkout_id": cart["checkout_id"],
                "revision": cart["revision"],
                "quantity": 1,
            },
        )
        assert done.status_code == 200, done.text
        cart = done.json()


def addons(browser: TestClient, locale: str = "vi") -> list[dict[str, object]]:
    answer = browser.get(f"/api/cart/addons?locale={locale}")
    assert answer.status_code == 200, answer.text
    assert answer.headers["cache-control"] == "no-store"
    return [
        {
            **{key: item[key] for key in ("sku", "reason", "because", "bike")},
            "slug": item["card"]["slug"],
            "category": item["card"]["category"],
        }
        for item in answer.json()
    ]


def sold_out(slug: str) -> None:
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(Inventory)
            .where(
                Inventory.variant_id.in_(
                    select(Variant.id)
                    .join(Product, Product.id == Variant.product_id)
                    .where(Product.slug == slug)
                )
            )
            .values(on_hand=0)
        )


def slugs_of(category: str) -> list[str]:
    with Session(database_engine()) as db:
        return list(
            db.scalars(
                select(Product.slug)
                .where(Product.category == category, Product.kind != "bike")
                .order_by(Product.slug)
            )
        )


def test_cart_addons_learn_from_orders_and_keep_to_stock_and_fit(shop: None) -> None:
    lock_slug, light_slug = slugs_of("lock")[0], slugs_of("light-set")[0]
    # Without a cart there is nothing to add to.
    assert addons(client()) == []

    guest = client()
    add(guest, lock_slug)
    basics = addons(guest)
    assert 1 <= len(basics) <= 3
    assert {item["reason"] for item in basics} == {"basic"}
    assert "lock" not in {item["category"] for item in basics}

    buyers = [person() for _ in range(3)]
    for buyer in buyers:
        bought(buyer, lock_slug, light_slug)
    for _ in range(4):
        bought(buyers[0], slugs_of("cleaner")[0])
    first, *rest = addons(guest)
    assert (first["slug"], first["reason"]) == (light_slug, "bought_together")
    assert first["because"] and first["bike"] is None
    # The one variant on sale goes straight into the cart.
    assert first["sku"]
    assert len(rest) <= 2 and all(item["reason"] == "basic" for item in rest)
    text = guest.get("/api/cart/addons").text
    assert not any(str(value) in text for buyer in buyers for value in buyer)
    assert "Người Mua Khác" not in text

    sold_out(light_slug)
    assert light_slug not in {item["slug"] for item in addons(guest)}


def test_an_item_that_mounts_on_a_bike_needs_a_bike_it_fits(shop: None) -> None:
    lock_slug, rack_slug = slugs_of("lock")[0], "jett-alloy-rear-rack"
    pads = "jett-triple-compound-72mm-brake-pads"
    for _ in range(3):
        bought(person(), lock_slug, rack_slug, pads)
    other = person()
    for _ in range(12):
        bought(other, slugs_of("cleaner")[0])

    # No bike is known, so nobody can say the rack fits.
    guest = client()
    add(guest, lock_slug)
    assert rack_slug not in {item["slug"] for item in addons(guest)}

    add(guest, "trek-fx-2-gen-4")
    found = {item["slug"]: item for item in addons(guest, "en")}
    assert "Trek FX" in str(found[rack_slug]["bike"])
    assert pads not in found  # rim pads, disc brakes

    # A signed-in customer's own bike counts too.
    owner = person()
    bought(owner, "trek-fx-2-gen-4")
    browser = client(owner[0])
    add(browser, lock_slug)
    assert rack_slug in {item["slug"] for item in addons(browser)}

    # What staff measured on the stock wins over the published specs.
    with Session(database_engine()) as db, db.begin():
        host, item = variant(db, "trek-fx-2-gen-4"), variant(db, rack_slug)
        for row in db.scalars(
            select(Inventory)
            .join(Variant, Variant.id == Inventory.variant_id)
            .where(Variant.product_id.in_([host.product_id, item.product_id]))
        ):
            row.lot = "checked"
        source = {
            "kind": "measurement",
            "reference": "test",
            "recorded_on": "2026-12-01",
        }
        for attachment in db.scalars(
            select(Variant).where(Variant.product_id == item.product_id)
        ):
            db.add(
                HardwareFitEvidence(
                    host_variant_id=host.id,
                    attachment_variant_id=attachment.id,
                    host_revision=host.revision,
                    attachment_revision=attachment.revision,
                    interface="rack_mount",
                    host_lot="checked",
                    attachment_lot="checked",
                    evidence={
                        "dimensions": {"kind": "inspected"},
                        "curated_conflict": "eyelets_blocked",
                        "host_source": source,
                        "attachment_source": source,
                        "installation_source": source,
                    },
                )
            )
    assert rack_slug not in {item["slug"] for item in addons(guest)}


def test_the_home_block_shows_only_the_customers_own_things(shop: None) -> None:
    def home(browser: TestClient) -> dict[str, Any]:
        answer = browser.get("/api/me/home?locale=en")
        assert answer.status_code == 200, answer.text
        assert answer.headers["cache-control"] == "no-store"
        found: dict[str, Any] = answer.json()
        return found

    nothing = {"on": False, "gear": [], "services": []}
    assert home(client()) == nothing
    stale = client()
    stale.cookies.set(session_cookie, "ended")
    assert home(stale) == nothing
    newcomer = client(person()[0])
    assert home(newcomer) == {**nothing, "on": True}

    owner = person()
    order_id, (unit, _) = bought(owner, "trek-fx-2-gen-4", slugs_of("lock")[0])
    browser = client(owner[0])
    mine = home(browser)
    assert 1 <= len(mine["gear"]) <= 3
    assert all(item["reason"] == "fits_bike" and item["bike"] for item in mine["gear"])
    [service] = mine["services"]
    assert (service["order_id"], service["bike"]) == (str(order_id), "trek-fx-2-gen-4")
    with Session(database_engine()) as db:
        left = datetime.fromisoformat(service["until"]) - database_time(db)
    assert timedelta(days=334) < left <= timedelta(days=335)
    # Nobody else's block changes.
    assert home(newcomer) == {**nothing, "on": True}

    # Without a bike, what others bought with the customer's own goods.
    light_slug = slugs_of("light-set")[0]
    for _ in range(3):
        bought(person(), slugs_of("lock")[0], light_slug)
    walker = person()
    for _ in range(4):
        bought(walker, slugs_of("lock")[1])
        bought(person(), slugs_of("cleaner")[0])
    [gear] = home(client(walker[0]))["gear"]
    assert (gear["card"]["slug"], gear["reason"]) == (
        light_slug,
        "bought_together",
    )

    mine = home(browser)  # what others buy has changed since
    # The switch: signed in, from the shop's own pages, for this account only.
    assert client().put("/api/me/home", json={"on": False}).status_code == 403
    refused = client().put("/api/me/home", headers=headers, json={"on": False})
    assert refused.status_code == 401
    done = browser.put("/api/me/home", headers=headers, json={"on": False})
    assert done.status_code == 204, done.text
    assert home(browser) == nothing
    assert home(newcomer)["on"] is True
    browser.put("/api/me/home", headers=headers, json={"on": True})
    assert home(browser) == mine

    # A bike on its way back is no longer theirs to equip or service.
    with Session(database_engine()) as db, db.begin():
        db.add(
            ReturnClaim(
                order_id=order_id,
                unit_id=unit,
                cutoff_at=database_time(db),
                requested_at=database_time(db),
                reason="test",
                issue="change_of_mind",
                status="requested",
            )
        )
    after = home(browser)
    assert after["services"] == []
    assert all(item["reason"] != "fits_bike" for item in after["gear"])


def test_staff_see_which_orders_are_demo_data(shop: None) -> None:
    real, _ = bought(person(), slugs_of("lock")[0])
    demo, _ = bought(person(domain=demo_activity_domain), slugs_of("lock")[0])
    admin = client(person("admin")[0], "admin")
    rows = {row["id"]: row["demo"] for row in admin.get("/api/admin/orders").json()}
    assert rows == {str(real): False, str(demo): True}
    assert admin.get(f"/api/admin/orders/{demo}").json()["demo"] is True
    assert admin.get("/api/admin/suggestions").json() == {"orders": 2, "demo_orders": 1}
    assert client(person()[0]).get("/api/admin/suggestions").status_code in (401, 403)


def cheapest_first(category: str) -> list[str]:
    """The order of a group's products while nothing has been sold."""
    with Session(database_engine()) as db:
        return list(
            db.scalars(
                select(Product.slug)
                .join(Variant, Variant.product_id == Product.id)
                .where(Product.category == category, Product.kind != "bike")
                .group_by(Product.id)
                .order_by(func.min(Variant.price_vnd), Product.slug)
            )
        )


def test_add_ons_learned_from_demo_orders_say_so(shop: None) -> None:
    lock_slug, light_slug = slugs_of("lock")[0], slugs_of("light-set")[0]
    guest = client()
    add(guest, lock_slug)

    def pair() -> dict[str, Any]:
        found: list[dict[str, Any]] = guest.get("/api/cart/addons").json()
        assert not any(item["demo"] for item in found if item["reason"] == "basic")
        [item] = [item for item in found if item["reason"] == "bought_together"]
        assert item["card"]["slug"] == light_slug
        return item

    for _ in range(3):
        bought(person(), lock_slug, light_slug)
    for _ in range(4):
        bought(person(), slugs_of("cleaner")[0])
    assert pair()["demo"] is False
    # One simulated order in the count is enough to say it.
    bought(person(domain=demo_activity_domain), lock_slug, light_slug)
    assert pair()["demo"] is True


def test_one_buyer_does_not_change_which_product_is_shown(shop: None) -> None:
    cheap, dear = cheapest_first("lock")[:2]
    guest = client()
    add(guest, slugs_of("light-set")[0])

    def offered() -> str:
        return next(
            str(item["slug"]) for item in addons(guest) if item["category"] == "lock"
        )

    assert offered() == cheap
    # A rare item must not come up because one other person bought it, however often.
    regular = person()
    for _ in range(5):
        bought(regular, dear)
    assert offered() == cheap
    for _ in range(2):
        bought(person(), dear)
    assert offered() == dear


def test_one_guest_in_three_browsers_is_one_buyer(shop: None) -> None:
    lock_slug, light_slug = slugs_of("lock")[0], slugs_of("light-set")[0]
    email = f"{uuid4().hex}@example.test"
    for spelling in (email, email.upper(), email):
        order_id, _ = bought((person()[0], spelling), lock_slug, light_slug)
        with Session(database_engine()) as db, db.begin():
            db.get_one(Order, order_id).principal = uuid4()  # a guest session
    for _ in range(4):
        bought(person(), slugs_of("cleaner")[0])
    guest = client()
    add(guest, lock_slug)
    assert {item["reason"] for item in addons(guest)} == {"basic"}


def test_the_customer_chooses_the_size_also_when_one_is_left(shop: None) -> None:
    helmet = next(slug for slug in slugs_of("adult") if len(sizes_of(slug)) > 1)
    with Session(database_engine()) as db, db.begin():
        left = variant(db, helmet)
        others = select(Variant.id).where(
            Variant.product_id == left.product_id, Variant.id != left.id
        )
        db.execute(
            update(Inventory).where(Inventory.variant_id.in_(others)).values(on_hand=0)
        )
    for slug in slugs_of("adult"):
        if slug != helmet:
            sold_out(slug)
    guest = client()
    add(guest, slugs_of("lock")[0])
    found = {item["slug"]: item for item in addons(guest)}
    assert found[helmet]["sku"] is None


def sizes_of(slug: str) -> list[str | None]:
    with Session(database_engine()) as db:
        return list(
            db.scalars(
                select(Variant.sku)
                .join(Product, Product.id == Variant.product_id)
                .where(Product.slug == slug)
            )
        )


def test_an_add_on_that_ends_delivery_says_so(shop: None) -> None:
    with Session(database_engine()) as db, db.begin():
        variant(db, cheapest_first("lock")[0]).weight_grams = None
        variant(db, slugs_of("light-set")[0]).weight_grams = 300
    guest = client()
    add(guest, "camelbak-podium-620")
    told = {
        item["card"]["category"]: item["pickup_only"]
        for item in guest.get("/api/cart/addons").json()
    }
    assert told["lock"] is True
    assert told["light-set"] is False


def test_the_cart_offers_one_helmet_for_a_grown_up(shop: None) -> None:
    for _ in range(3):
        bought(person(), "canyon-endurace-cf-6", slugs_of("adult")[0])
    for _ in range(8):
        bought(person(), slugs_of("cleaner")[0])
    guest = client()
    add(guest, "canyon-endurace-cf-6")
    kinds = [item["category"] for item in addons(guest)]
    assert kinds.count("adult") + kinds.count("road") == 1
    # Nor a second one beside the helmet in the cart.
    add(guest, slugs_of("road")[0])
    assert not {"adult", "road"} & {item["category"] for item in addons(guest)}


def test_the_switch_also_keeps_the_own_bike_out_of_the_cart(shop: None) -> None:
    lock_slug, rack_slug = slugs_of("lock")[0], "jett-alloy-rear-rack"
    for _ in range(3):
        bought(person(), lock_slug, rack_slug)
    for _ in range(8):
        bought(person(), slugs_of("cleaner")[0])
    owner = person()
    bought(owner, "trek-fx-2-gen-4")
    browser = client(owner[0])
    add(browser, lock_slug)
    assert rack_slug in {item["slug"] for item in addons(browser)}
    done = browser.put("/api/me/home", headers=headers, json={"on": False})
    assert done.status_code == 204
    assert all(item["bike"] is None for item in addons(browser))
    # Also not the bike the customer chose for an item in the cart.
    with Session(database_engine()) as db, db.begin():
        unit = db.scalars(
            select(OrderUnit.id)
            .join(OrderLine, OrderLine.id == OrderUnit.line_id)
            .join(Order, Order.id == OrderLine.order_id)
            .where(Order.principal == owner[0])
        ).one()
        db.scalars(
            select(CartLine)
            .join(Checkout, Checkout.id == CartLine.checkout_id)
            .where(Checkout.user_id == owner[0])
        ).one().bike_unit_id = unit
    assert all(item["bike"] is None for item in addons(browser))
    browser.put("/api/me/home", headers=headers, json={"on": True})
    assert rack_slug in {item["slug"] for item in addons(browser)}


def test_goods_on_their_way_back_suggest_nothing(shop: None) -> None:
    lock_slug, light_slug = slugs_of("lock")[0], slugs_of("light-set")[0]
    for _ in range(3):
        bought(person(), lock_slug, light_slug)
    for _ in range(4):
        bought(person(), slugs_of("cleaner")[0])
    owner = person()
    order_id, [unit] = bought(owner, lock_slug)
    browser = client(owner[0])
    assert len(browser.get("/api/me/home").json()["gear"]) == 1
    with Session(database_engine()) as db, db.begin():
        db.add(
            ReturnClaim(
                order_id=order_id,
                unit_id=unit,
                cutoff_at=database_time(db),
                requested_at=database_time(db),
                reason="test",
                issue="change_of_mind",
                status="requested",
            )
        )
    assert browser.get("/api/me/home").json()["gear"] == []


def test_store_staff_count_only_the_orders_of_their_store(shop: None) -> None:
    bought(person(domain=demo_activity_domain), slugs_of("lock")[0])
    bought(person(), slugs_of("lock")[0])
    clerks = {}
    with Session(database_engine()) as db, db.begin():
        for store in db.scalars(select(Store.id).order_by(Store.id)):
            clerk = User(
                email=f"{uuid4().hex}@example.test", role="staff", store_id=store
            )
            db.add(clerk)
            db.flush()
            clerks[store] = clerk.id
    here, *others = clerks
    seen = {
        store: client(clerks[store], "staff").get("/api/admin/suggestions").json()
        for store in clerks
    }
    assert seen[here] == {"orders": 2, "demo_orders": 1}
    assert others
    for store in others:
        assert seen[store] == {"orders": 0, "demo_orders": 0}


def test_the_orders_are_counted_once_for_many_customers(
    shop: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(suggestions, "keep_seconds", 600.0)
    counted = []
    count = suggestions.past_baskets

    def counting(db: Session, buyer: UUID | None = None) -> dict[UUID, Basket]:
        counted.append(buyer)
        return count(db, buyer)

    monkeypatch.setattr(suggestions, "past_baskets", counting)
    owner = person()
    bought(owner, slugs_of("lock")[0])
    for _ in range(3):
        guest = client()
        add(guest, slugs_of("lock")[0])
        assert addons(guest)
    client(owner[0]).get("/api/me/home")
    assert counted == [None, owner[0]]


def test_a_used_or_late_first_service_is_not_offered(shop: None) -> None:
    owner = person()
    order_id, [unit] = bought(owner, "trek-fx-2-gen-4")
    # More than a year ago: that bike has no free service any more.
    with Session(database_engine()) as db:
        long_ago = database_time(db) - timedelta(days=366)
        store_id = db.scalars(select(Store.id).order_by(Store.id)).first()
    bought(owner, "trek-fx-2-gen-4", at=long_ago)
    browser = client(owner[0])
    [service] = browser.get("/api/me/home").json()["services"]
    assert service["order_id"] == str(order_id)
    assert store_id is not None
    done = browser.post(
        f"/api/orders/{order_id}/first-service",
        headers={**headers, "Idempotency-Key": uuid4().hex},
        json={
            "store_id": store_id,
            "starts_at": at(open_days(store_id, 1)[0], 0),
            "service_revision": 1,
            "contact": "0901234567",
            "unit_id": str(unit),
        },
    )
    assert done.status_code == 201, done.text
    assert browser.get("/api/me/home").json()["services"] == []


def test_a_free_service_that_was_switched_off_is_not_offered(shop: None) -> None:
    owner = person()
    bought(owner, "trek-fx-2-gen-4")
    browser = client(owner[0])
    assert len(browser.get("/api/me/home").json()["services"]) == 1
    with switched_off("first-year-service"):
        assert browser.get("/api/me/home").json()["services"] == []


def test_three_items_at_most_and_none_the_shop_withdrew(shop: None) -> None:
    lock_slug, light_slug = slugs_of("lock")[0], slugs_of("light-set")[0]
    others = [slugs_of(name)[0] for name in ("lube", "gloves", "floor-pump")]
    for _ in range(3):
        bought(person(), lock_slug, light_slug, *others)
    for _ in range(4):
        bought(person(), slugs_of("cleaner")[0])
    guest = client()
    add(guest, lock_slug)
    # Four groups go with the lock, before the plain rule adds any.
    assert len(addons(guest)) == 3
    assert light_slug in {item["slug"] for item in addons(guest)}
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(Product)
            .where(Product.slug == light_slug)
            .values(lifecycle="archived")
        )
    assert light_slug not in {item["slug"] for item in addons(guest)}
    with Session(database_engine()) as db, db.begin():
        db.execute(
            update(Product).where(Product.slug == light_slug).values(lifecycle="active")
        )
        variant(db, light_slug).archived = True
    assert light_slug not in {item["slug"] for item in addons(guest)}
