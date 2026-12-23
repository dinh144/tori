import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from difflib import get_close_matches
from typing import Annotated, Literal
from uuid import UUID

from fastapi import HTTPException, Request, Response
from pydantic import Field, JsonValue, ValidationError
from sqlalchemy import Select, Text, cast, func, or_, select
from sqlalchemy.orm import Session

from tori.assistant import Input, Proposal, ProposalRequest, propose
from tori.catalogue import (
    Kind,
    Language,
    availability,
    catalogue_poster,
    photo_query,
    photo_url,
    product_detail,
    quantity,
    visible_variants,
)
from tori.fit import ChartKey, find_fit
from tori.hardware_fit import Check, check_hardware
from tori.models import (
    Bike,
    Order,
    OrderClaim,
    Product,
    ProductPhoto,
    ProductTranslation,
    Variant,
)
from tori.public_stock import StoreCode, snapshot, store_codes, stores
from tori.rates import database_time, local_time
from tori.support import availability as staff_availability
from tori.support import schedule

# More would make the prompt long. The longest record of the shop has 21.
MOST_VARIANTS = 24
MOST_HITS = 8
Slug = Annotated[str, Field(min_length=1, max_length=100, pattern=r"^[a-z0-9-]+$")]
Sku = Annotated[str, Field(min_length=1, max_length=128)]
Price = Annotated[int, Field(strict=True, ge=0, le=2**53 - 1)]


Hits = Select[Product, str, int | None, int, UUID]


class Search(Input):
    kind: Annotated[
        Kind | None,
        Field(description="Department; road and kids are shared categories."),
    ] = None
    category: Annotated[str | None, Field(min_length=1, max_length=60)] = None
    min_price_vnd: Price | None = None
    max_price_vnd: Price | None = None
    size: Annotated[str | None, Field(min_length=1, max_length=30)] = None
    keywords: Annotated[str | None, Field(min_length=1, max_length=80)] = None
    in_stock: Annotated[bool, Field(strict=True)] = False
    order: Literal["price_asc", "price_desc"] = "price_asc"


class Details(Input):
    product_ids: list[Slug] = Field(min_length=1, max_length=3)


class StoreStock(Input):
    sku: Sku
    store: StoreCode | None = None


class Size(Input):
    chart: ChartKey
    height_cm: float = Field(strict=True, gt=0, le=300)


class HardwareCheck(Input, Check):
    pass


class CartItem(Input):
    sku: Sku
    quantity: int = Field(1, strict=True, ge=1, le=5)


class Handover(Input):
    reason: Literal["product", "fit", "order", "complaint", "other"]


TOOLS: dict[str, tuple[type[Input], str]] = {
    "search_products": (
        Search,
        (
            "Search the shop. One or two hits come with their full records and variant SKUs. Kinds and exact category slugs, with the words of customers: "
            "bike: road (xe đua, xe cuộc), city (xe phố, đường phố, đi làm), mtb (xe địa hình, leo núi), gravel, folding (xe gấp, gấp gọn), e-bike (xe điện, trợ lực), kids (xe trẻ em, cho bé); "
            "helmet (mũ, nón bảo hiểm): adult (người lớn), kids (trẻ em), road; "
            "accessory: front-light (đèn trước), rear-light (đèn hậu, đèn sau), light-set (bộ đèn), lock (khóa), bottle (bình nước), bottle-cage (gọng bình), bottle-cage-mount (đế gắn gọng bình), bag (túi), fender (chắn bùn); "
            "tool: mini-pump (bơm mini, mang theo), floor-pump (bơm đứng, bơm sàn), multi-tool (bộ dụng cụ), tyre-lever (cây nạy lốp), tyre-tool (dụng cụ lốp); "
            "part: saddle (yên), pedals (bàn đạp), chain (xích, sên), tyre (lốp, vỏ xe), bar-tape (băng quấn tay lái); "
            "wear: jersey (áo), gloves (găng tay), socks (tất, vớ); electronics: gps-computer (đồng hồ, máy GPS), cadence-sensor (cảm biến guồng chân). "
            "Prefer a category to Vietnamese keywords for item types. Keywords are optional AND terms for brand, model or specification."
        ),
    ),
    "get_products": (
        Details,
        "Get recorded facts and variant SKUs for one to three product slugs. Use for comparisons and for products whose full record you do not have yet. Null means not recorded.",
    ),
    "get_store_stock": (
        StoreStock,
        "Check actual sellable stock for a specific variant SKU, in hcmc and/or hanoi.",
    ),
    "find_size": (
        Size,
        "Manufacturer reference for Giant Escape Disc 2 (city), Defy Advanced 2 (road), Talon 1 (mountain) or Revolt 2 (gravel). A guide only; never apply it to a different model.",
    ),
    "check_part_fit": (
        HardwareCheck,
        "Check exact SKUs and lots using workshop fit rules. Missing or unverified evidence means unknown; never infer fit from a product name.",
    ),
    "get_shop_facts": (
        Input,
        "Published store names, pickup/workshop links and staff availability. Store street addresses and opening hours have not been published.",
    ),
    "get_my_orders": (
        Input,
        "Read the signed-in customer's recent order states and dates. No identity or order ID argument.",
    ),
    "propose_cart_item": (
        CartItem,
        "Prepare a proposal for the customer to confirm. Use only on an explicit request and an exact SKU from the records of this turn. Never adds to cart by itself.",
    ),
    "handover_to_staff": (
        Handover,
        "Offer the staff chat link. Does not send a message by itself.",
    ),
}

_needed = {
    "distinct_active_variants_required": "The exact SKU (part number) of both parts, from this shop's catalogue.",
    "exact_stock_lots_required": "The lot code on each of the two parts; workshop staff can read it.",
}

_accents = "àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ"
_unaccented = "a" * 17 + "e" * 11 + "i" * 5 + "o" * 17 + "u" * 11 + "y" * 5 + "d"


def plain(text: str) -> str:
    return text.lower().translate(str.maketrans(_accents, _unaccented))


def by_ear(word: str) -> str:
    """One spelling for letters that sound alike, so "trech" and "canion" are found."""
    for written, heard in (
        *(("ch", "k"), ("ph", "f"), ("sh", "s"), ("th", "t")),
        *(("c", "k"), ("x", "s"), ("z", "s"), ("y", "i")),
    ):
        word = word.replace(written, heard)
    return re.sub(r"(.)\1", r"\1", word)


def closest(words: list[str], known: set[str]) -> list[str]:
    """Words of the catalogue in place of misspelled ones. Digits have to be exact."""
    heard = {by_ear(word): word for word in sorted(known) if len(word) > 3}
    return [
        heard[found[0]]
        if part not in known
        and len(part) > 3
        and part.isalpha()
        and (found := get_close_matches(by_ear(part), heard, n=1, cutoff=0.85))
        else part
        for word in words
        for part in re.findall(r"[^\W\d_]+|\d+(?:\.\d+)?", word)
    ]


class Card(Input):
    slug: str
    kind: str
    category: str
    name: str
    poster_path: str | None
    from_price_vnd: int | None
    available: int | None
    specs: dict[str, JsonValue] | None = None

    def facts(self) -> dict[str, JsonValue]:
        return self.model_dump(
            exclude={"poster_path"}, exclude_none=False, exclude_unset=True
        )


def having(query: Hits, words: list[str]) -> Hits:
    haystack = func.translate(
        func.lower(
            func.concat_ws(
                " ",
                Product.slug,
                ProductTranslation.name,
                ProductTranslation.description,
                cast(Product.specs, Text),
            )
        ),
        _accents,
        _unaccented,
    )
    for word in words:
        query = query.where(haystack.contains(word, autoescape=True))
    return query


def search(db: Session, data: Search, locale: Language) -> list[Card]:
    if (
        data.min_price_vnd is not None
        and data.max_price_vnd is not None
        and data.min_price_vnd > data.max_price_vnd
    ):
        return []
    price = func.min(Variant.price_vnd)
    poster = (
        photo_query(Product.id)
        .with_only_columns(ProductPhoto.id)
        .limit(1)
        .scalar_subquery()
    )
    query = (
        select(Product, ProductTranslation.name, price, func.sum(quantity), poster)
        .outerjoin(Bike, Product.bike_id == Bike.id)
        .join(ProductTranslation, ProductTranslation.product_id == Product.id)
        .join(Variant, Variant.product_id == Product.id)
        .outerjoin(availability, availability.c.variant_id == Variant.id)
        .where(
            Product.lifecycle == "active",
            or_(Product.bike_id.is_(None), Bike.published),
            ProductTranslation.locale == locale,
            visible_variants,
        )
        .group_by(Product.id, ProductTranslation.name)
        .order_by(
            (price.asc() if data.order == "price_asc" else price.desc()).nulls_last(),
            Product.slug,
        )
        .limit(MOST_HITS)
    )
    if data.kind is not None:
        query = query.where(Product.kind == data.kind)
    if data.category is not None:
        query = query.where(Product.category == data.category)
    if data.size is not None:
        query = query.where(
            func.upper(Variant.options["size"].astext) == data.size.upper()
        )
    if data.min_price_vnd is not None:
        query = query.where(Variant.price_vnd >= data.min_price_vnd)
    if data.max_price_vnd is not None:
        query = query.where(Variant.price_vnd <= data.max_price_vnd)
    if data.in_stock:
        query = query.where(quantity > 0)
    words = re.findall(r"[\w-]+", plain(data.keywords or ""))
    rows = db.execute(having(query, words)).all()
    if words and not rows:
        slugs = db.scalars(
            select(Product.slug)
            .outerjoin(Bike, Bike.id == Product.bike_id)
            .where(
                Product.lifecycle == "active",
                or_(Product.bike_id.is_(None), Bike.published),
            )
        )
        known = {part for slug in slugs for part in slug.split("-")}
        if (likely := closest(words, known)) != words:
            rows = db.execute(having(query, likely)).all()
    return [
        Card(
            slug=product.slug,
            kind=product.kind,
            category=product.category,
            name=name,
            poster_path=photo_url(photo_id) if photo_id else catalogue_poster(product),
            from_price_vnd=amount,
            available=stock,
        )
        for product, name, amount, stock, photo_id in rows
    ]


@dataclass
class ToolResult:
    facts: JsonValue
    cards: list[Card] = field(default_factory=list)
    proposal: Proposal | None = None
    handover: str | None = None
    comparison: bool = False
    # The size and colour of the SKU, for the visitor.
    options: dict[str, str] | None = None
    # What to send instead when the facts would make the prompt too long.
    brief: JsonValue = None


def recorded_weight(provenance: Mapping[str, JsonValue] | None) -> str | None:
    """The source's own weight. Bare numbers are skipped: some sources give pounds."""
    weight = (provenance or {}).get("weight")
    if isinstance(weight, dict) and isinstance(weight.get("kg"), int | float):
        return " ".join(
            str(part) for part in (weight.get("qualifier"), weight["kg"], "kg") if part
        )
    if isinstance(weight, str) and re.search(r"\d\s*kg\b", weight, re.IGNORECASE):
        return " ".join(weight.split())
    return None


def model_weights(
    provenance: Mapping[str, JsonValue] | None, grams: Mapping[str, int | None]
) -> dict[str, str]:
    """The maker's one figure for the model, by SKU: not the weight of that size."""
    sources = (provenance or {}).get("variant_weight_sources")
    return {
        sku: str(source["quoted_figure"])
        for sku, source in (sources if isinstance(sources, dict) else {}).items()
        if isinstance(source, dict)
        and source.get("status") == "model_figure"
        and source.get("source_grams") == grams.get(sku)
    }


def details(db: Session, data: Details, locale: Language) -> ToolResult:
    cards: list[Card] = []
    facts: list[JsonValue] = []
    for slug in dict.fromkeys(data.product_ids):
        variants = {
            sku: grams
            for sku, grams in db.execute(
                select(Variant.sku, Variant.weight_grams)
                .join(Product, Product.id == Variant.product_id)
                .outerjoin(Bike, Product.bike_id == Bike.id)
                .where(
                    Product.slug == slug,
                    or_(Product.bike_id.is_(None), Bike.published),
                    visible_variants,
                )
            )
        }
        if not variants:
            continue
        try:
            product = product_detail(slug, db, locale)
        except HTTPException as error:
            if error.status_code != 404:
                raise
            continue
        prices = [
            item.price_vnd for item in product.variants if item.price_vnd is not None
        ]
        card = Card(
            slug=slug,
            kind=product.kind,
            category=product.category,
            name=product.name,
            poster_path=product.media.poster_path if product.media else None,
            from_price_vnd=min(prices, default=None),
            available=sum(item.available for item in product.variants),
            specs=product.specs,
        )
        cards.append(card)
        product_facts = card.facts()
        if weight := recorded_weight(product.provenance):
            product_facts["recorded_weight"] = weight
        if model := model_weights(product.provenance, variants):
            product_facts["maker_weight_for_the_model_not_each_size"] = next(
                iter(model.values())
            )
        product_facts["variants"] = [
            {
                "sku": item.sku,
                "price_vnd": item.price_vnd,
                "options": dict(item.options),
                "available": item.available,
                "weight_grams": None if item.sku in model else variants.get(item.sku),
            }
            for item in product.variants[:MOST_VARIANTS]
        ]
        facts.append(product_facts)
    return ToolResult(facts, cards, comparison=len(cards) > 1)


def own_orders(db: Session, customer_id: UUID | None) -> ToolResult:
    if customer_id is None:
        return ToolResult({"error": "sign_in_to_view_orders"})
    rows = db.execute(
        select(Order.state, Order.deadline)
        .outerjoin(OrderClaim)
        .where(or_(Order.principal == customer_id, OrderClaim.user_id == customer_id))
        .order_by(Order.deadline.desc(), Order.id)
        .limit(5)
    )
    return ToolResult(
        [
            {
                "state": state,
                "payment_due_on": deadline.astimezone(local_time).date().isoformat()
                if state == "pending"
                else None,
            }
            for state, deadline in rows
        ]
    )


def run_tool(
    db: Session,
    request: Request,
    response: Response,
    customer_id: UUID | None,
    locale: Language,
    name: str,
    arguments: object,
) -> ToolResult:
    if name not in TOOLS:
        return ToolResult({"error": "unknown_tool"})
    try:
        args = TOOLS[name][0].model_validate(arguments)
    except ValidationError:
        invalid: dict[str, JsonValue] = {"error": "invalid_tool_arguments"}
        if name == "check_part_fit":
            invalid["needed"] = _needed["distinct_active_variants_required"]
        return ToolResult(invalid)

    if isinstance(args, Search):
        hits = search(db, args, locale)
        brief: list[JsonValue] = [card.facts() for card in hits]
        if 0 < len(hits) < 3:
            # The full records now save the model a second look-up.
            found = Details(product_ids=[card.slug for card in hits])
            return ToolResult(details(db, found, locale).facts, hits, brief=brief)
        return ToolResult(brief, hits)
    if isinstance(args, Details):
        return details(db, args, locale)
    if isinstance(args, StoreStock):
        counts: dict[str, JsonValue] = {}
        for code in (args.store,) if args.store else store_codes:
            try:
                result = snapshot(code, locale, args.sku)
            except HTTPException as error:
                if error.status_code != 404:
                    raise
                continue
            if result.entries:
                counts[code] = result.entries[0].available
        return ToolResult(
            {"sku": args.sku, "available_by_store": counts}
            if counts
            else {"error": "unknown_sku_or_store"},
            options=db.scalar(select(Variant.options).where(Variant.sku == args.sku)),
        )
    if isinstance(args, Size):
        return ToolResult(find_fit(args.chart, args.height_cm).model_dump(mode="json"))
    if isinstance(args, HardwareCheck):
        decision = check_hardware(db, args)
        return ToolResult(
            {
                "result": decision.result,
                "reason": decision.reason,
                "needed": _needed.get(decision.reason),
            }
        )
    if isinstance(args, CartItem):
        proposal = propose(
            ProposalRequest(intent="propose", **args.model_dump()),
            request,
            response,
            db,
        )
        return ToolResult(
            {
                "sku": proposal.sku,
                "unit_vnd": proposal.unit_vnd,
                "quantity": proposal.quantity,
                "state": "awaiting_customer_confirmation",
            },
            proposal=proposal,
        )
    if isinstance(args, Handover):
        return ToolResult({"state": "staff_link_shown"}, handover=args.reason)
    if name == "get_my_orders":
        return own_orders(db, customer_id)
    now = database_time(db).astimezone(local_time)
    opened, next_open = staff_availability(schedule(db), now)
    return ToolResult(
        {
            "stores": [item.model_dump() for item in stores(db, response, locale)],
            "store_address_and_hours": "unpublished",
            "staff_available": opened,
            "next_staff_open": next_open.isoformat() if next_open else None,
        }
    )
