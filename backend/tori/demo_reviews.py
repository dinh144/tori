"""The sample reviews that `python -m tori.demo --activity` adds.

Each belongs to a demo customer who received the item, and carries the sample mark, so
the shop labels it and leaves it out of every rating. These are real brands, so the words
say nothing about a product, good or bad: only about choosing a size, ordering, pickup,
delivery and service at the shop.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from random import Random

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from tori.demo_activity import customer_email, demo_order
from tori.demo_history import History, Plan
from tori.demo_life import scaled_count
from tori.models import (
    OrderHistory,
    OrderLine,
    Product,
    Review,
    Shipment,
    User,
    Variant,
)
from tori.reviews import received_lines

gear_reviews = 55
gear_products = 14
# Goods the shop helps to choose a size of. Never a helmet or a child's bike: whether
# those fit is a matter of safety. Folding bikes come in handlebar heights instead.
sized_goods = ("gloves", "shoes", "jersey", "bib-shorts")
sized_bikes = ("road", "gravel", "mtb", "city", "e-bike")
size_words = (
    "Phân vân giữa hai cỡ, nhân viên đo giúp rồi tư vấn nên mình chọn được.",
    "Mình hỏi cách chọn cỡ trước khi đặt, nhân viên giải thích dễ hiểu.",
    "Chưa biết chọn cỡ nào, nhân viên hỏi vài câu rồi gợi ý cho mình.",
    "Trang ghi rõ các cỡ, chỗ nào chưa rõ thì mình hỏi cửa hàng.",
)
order_words = (
    "Đặt trên trang nhanh, các bước rõ ràng.",
    "Mình hỏi trước khi đặt, cửa hàng trả lời rõ ràng.",
    "Nhân viên trả lời lịch sự khi mình gọi hỏi về đơn.",
    "Lần đầu đặt ở đây, được hướng dẫn từng bước.",
    "Đặt xong là xem được đơn ngay trên trang.",
    "Mình cần thời gian để chọn, nhân viên không hối.",
    "Phí và tổng tiền ghi rõ trước khi đặt.",
    "Mình hỏi khá nhiều trước khi đặt, nhân viên vẫn kiên nhẫn trả lời.",
    "Trang cho biết cửa hàng nào còn hàng nên mình dễ đặt.",
)
# By stars: what cost a star is always the shop's service, never the product.
pickup_words = {
    5: (
        "Đến đúng giờ hẹn là nhận được ngay.",
        "Nhân viên kiểm tra đơn cùng mình rồi mới giao.",
        "Nhận ở quầy nhanh, nhân viên thân thiện.",
        "Thủ tục lúc đến nhận đơn giản.",
    ),
    4: (
        "Lúc đến nhận phải chờ một lát vì cửa hàng đông.",
        "Quầy nhận hàng hơi khó tìm, hỏi nhân viên thì được chỉ ngay.",
        "Đúng giờ hẹn nhưng vẫn phải đợi một lát mới tới lượt.",
    ),
    3: (
        "Có giờ hẹn mà vẫn phải chờ khá lâu mới tới lượt.",
        "Cửa hàng đông, đợi lâu mới có người hỗ trợ.",
        "Mình phải nhắc hai lần ở quầy mới được nhận hàng.",
    ),
}
delivery_words = {
    5: (
        "Người giao gọi trước khi tới, trả tiền mặt đơn giản.",
        "Hàng gói gọn gàng, người giao lịch sự.",
        "Người giao chờ mình kiểm tra đơn rồi mới đi.",
    ),
    4: (
        "Người giao gọi hơi sát giờ nên mình phải vội về nhà.",
        "Người giao tìm địa chỉ mất một lát, có gọi hỏi đường.",
        "Người giao tới hơi muộn trong ngày.",
    ),
    3: (
        "Đợi giao khá lâu, gọi hỏi thì cửa hàng có trả lời.",
        "Hàng tới trễ so với mình nghĩ, cửa hàng có gọi báo.",
        "Mình phải gọi hai lần mới biết khi nào hàng tới.",
    ),
}


@dataclass
class SampleReview:
    plan: Plan
    sku: str
    slug: str
    rating: int
    body: str
    days: int
    share: float


def plan_reviews(
    engine: Engine, history: History, seed: int, orders: int
) -> list[SampleReview]:
    """Who reviews what, the same on each run: one for each bike that was collected,
    the rest on the gear that sold most often."""
    # Its own numbers, so that the history itself stays as it was.
    rng = Random(f"reviews-{seed}")
    with Session(engine) as db:
        goods = {
            sku: (slug, kind, category)
            for sku, slug, kind, category in db.execute(
                select(Variant.sku, Product.slug, Product.kind, Product.category).join(
                    Product, Product.id == Variant.product_id
                )
            )
        }
        size = Variant.options["size"].astext
        choice = set(
            db.scalars(
                select(Product.slug)
                .join(Variant, Variant.product_id == Product.id)
                .group_by(Product.id)
                .having(func.count(size.distinct()) > 1)
            )
        )
    received = [
        plan
        for plan in history.orders
        if plan.outcome in ("collect", "deliver", "missed")
    ]
    chosen: list[tuple[Plan, str]] = []
    # Each customer speaks of an item once, however often they bought it.
    gear: dict[str, dict[int, tuple[Plan, str]]] = {}
    for plan in received:
        for sku in plan.basket:
            slug, kind, _ = goods[sku]
            if kind == "bike":
                chosen.append((plan, sku))
            else:
                gear.setdefault(slug, {}).setdefault(plan.customer, (plan, sku))
    popular = sorted(gear, key=lambda slug: (-len(gear[slug]), slug))[:gear_products]
    pool = [bought for slug in popular for bought in gear[slug].values()]
    chosen += rng.sample(pool, min(scaled_count(gear_reviews, orders), len(pool)))

    planned: list[SampleReview] = []
    used: set[tuple[str, str]] = set()
    for plan, sku in chosen:
        slug, kind, category = goods[sku]
        sizes = sized_bikes if kind == "bike" else sized_goods
        words = (
            (*size_words, *order_words)
            if kind != "helmet" and category in sizes and slug in choice
            else order_words
        )
        rating = rng.choices((3, 4, 5), (2, 5, 3))[0]
        service = delivery_words if plan.method == "cash_delivery" else pickup_words
        fresh = [text for text in words if (slug, text) not in used] or list(words)
        opening = rng.choice(fresh)
        used.add((slug, opening))
        handover = rng.choice(service[rating])
        # Five stars need no reason; fewer always say what went wrong.
        body = (
            opening if rating == 5 and rng.random() < 0.3 else f"{opening} {handover}"
        )
        planned.append(
            SampleReview(
                plan,
                sku,
                slug,
                rating,
                body,
                rng.randint(3, 30),
                rng.uniform(0.2, 0.9),
            )
        )
    return planned


def add_reviews(engine: Engine, planned: list[SampleReview], end: datetime) -> int:
    """How many were added; a review that is already there, shown or hidden, stays."""
    added = 0
    for item in planned:
        email = customer_email(item.plan.customer)
        with Session(engine) as db, db.begin():
            order = db.scalar(demo_order(item.plan.key, email))
            author = db.scalar(select(User.id).where(User.email == email))
            if order is None or author is None:
                continue
            # The same rule as for a real buyer: only what was received.
            line = db.scalar(
                received_lines(item.slug, author)
                .where(OrderLine.order_id == order.id, OrderLine.sku == item.sku)
                .limit(1)
            )
            if line is None:
                continue
            at = db.scalar(
                select(func.max(Shipment.delivered_at)).where(
                    Shipment.order_id == order.id
                )
            ) or db.scalar(
                select(func.max(OrderHistory.recorded_at)).where(
                    OrderHistory.order_id == order.id,
                    OrderHistory.operation == "collect",
                )
            )
            assert at is not None, item.plan.key
            room = max(end - at, timedelta())
            saved = db.scalar(
                insert(Review)
                .values(
                    line_id=line.id,
                    author_id=author,
                    rating=item.rating,
                    body=item.body,
                    display_name=f"Khách mẫu {item.plan.customer:02}",
                    hidden=True,
                    sample_shown=True,
                    created_at=at + min(timedelta(days=item.days), room * item.share),
                )
                .on_conflict_do_nothing(
                    index_elements=[Review.line_id, Review.author_id]
                )
                .returning(Review.id)
            )
            added += saved is not None
    return added
