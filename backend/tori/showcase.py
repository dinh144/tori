"""Add, list and remove the labelled samples on the pre-owned, rides and launch pages."""

import argparse
from datetime import datetime, time, timedelta
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import HTTPException
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from tori.admin_audit import audit_change, changed, fields, named
from tori.catalogue import catalogue_poster
from tori.db import database_engine
from tori.demo import rides
from tori.launch import count, open_voting
from tori.models import (
    Bike,
    DiscussionPost,
    Favourite,
    GroupRide,
    Inventory,
    LaunchItem,
    PreOwnedBike,
    Product,
    ProductTranslation,
    StockAlert,
    Store,
    User,
    Variant,
)
from tori.pre_owned import (
    ConditionGrade,
    InspectionChecks,
    PreOwnedCreate,
    write_pre_owned,
)
from tori.rates import database_time, local_time
from tori.rides import log, signed_up

ride_seeds = (
    *rides,
    (
        26,
        "hanoi",
        ("Dạo bãi giữa", "Red River island ride"),
        (
            "Chuyến đi nhẹ trên đường đất.",
            "An outing at an easy pace on dirt paths.",
        ),
        (110, 24, "medium"),
    ),
)
bike_seeds: tuple[tuple[str, ConditionGrade, int, str, str, InspectionChecks], ...] = (
    (
        "giant-escape-disc-2",
        "like_new",
        82,
        "Khung gần như mới, phanh bắt đều và gai lốp còn rõ.",
        "Nearly unmarked frame, even braking and plenty of tyre tread.",
        InspectionChecks(
            frame="excellent",
            brakes="excellent",
            drivetrain="excellent",
            wheels="excellent",
            tyres="excellent",
        ),
    ),
    (
        "trek-fx-2-gen-4",
        "good",
        70,
        "Có vết xước nhỏ ở càng sau, đã thay má phanh.",
        "Small scuff on the rear stay, with new brake pads.",
        InspectionChecks(
            frame="good",
            brakes="replaced",
            drivetrain="good",
            wheels="good",
            tyres="good",
        ),
    ),
    (
        "canyon-grizl-6",
        "fair",
        56,
        "Khung trầy sơn, bộ truyền động đã mòn nhưng sang số đều. Đã thay lốp sau.",
        "Paint scuffs and a worn drivetrain that still shifts cleanly. Rear tyre replaced.",
        InspectionChecks(
            frame="fair",
            brakes="good",
            drivetrain="fair",
            wheels="good",
            tyres="replaced",
        ),
    ),
)
ballot_seeds = (
    (
        "Bộ đèn đi phố",
        "City light set",
        "Bộ đèn sạc USB cho đường phố.",
        "USB-rechargeable lights for city riding.",
    ),
    (
        "Túi khung chống nước",
        "Water-resistant frame bag",
        "Túi nhỏ đựng dụng cụ và đồ ăn nhẹ.",
        "A small bag for tools and snacks.",
    ),
    (
        "Bơm tay có đồng hồ",
        "Mini pump with gauge",
        "Bơm gọn nhẹ cho chuyến đi dài.",
        "A compact pump for longer rides.",
    ),
)


type Sample = PreOwnedBike | GroupRide | LaunchItem


class ShowcaseError(Exception):
    pass


def sample_id(kind: str, number: int) -> UUID:
    return uuid5(NAMESPACE_URL, f"tori:showcase-{kind}:{number}")


def unit_code(number: int) -> str:
    return f"TORI-SHOWCASE-{number + 1}"


def present(db: Session) -> list[Sample]:
    """The samples in the database, locked so that no customer takes one meanwhile."""
    bikes = (
        select(PreOwnedBike)
        .join(Product)
        .where(
            PreOwnedBike.unit_code.in_(map(unit_code, range(len(bike_seeds)))),
            Product.provenance["showcase_sample"].astext == "true",
        )
        .order_by(PreOwnedBike.unit_code)
        .with_for_update()
    )
    outings = (
        select(GroupRide)
        .where(GroupRide.id.in_(sample_id("ride", n) for n in range(len(ride_seeds))))
        .order_by(GroupRide.starts_at, GroupRide.id)
        .with_for_update()
    )
    ballots = (
        select(LaunchItem)
        .where(
            LaunchItem.id.in_(sample_id("ballot", n) for n in range(len(ballot_seeds)))
        )
        .order_by(LaunchItem.id)
        .with_for_update()
    )
    return [*db.scalars(bikes), *db.scalars(outings), *db.scalars(ballots)]


def label(db: Session, row: Sample) -> str:
    if isinstance(row, PreOwnedBike):
        vi, en = (
            db.get_one(ProductTranslation, (row.product_id, locale)).name
            for locale in ("vi", "en")
        )
        return f"{row.unit_code} · {vi} / {en}"
    return f"{row.id} · {row.name_vi} / {row.name_en}"


def take_out(db: Session, row: Sample) -> bool:
    """Delete the sample, unless a customer has used it."""
    if isinstance(row, PreOwnedBike):
        return take_out_bike(db, row)
    if signed_up(db, row.id) if isinstance(row, GroupRide) else count(db, row.id):
        return False
    db.delete(row)
    db.flush()
    return True


def take_out_bike(db: Session, listing: PreOwnedBike) -> bool:
    product = db.get_one(Product, listing.product_id, with_for_update=True)
    variant = db.get_one(Variant, listing.variant_id, with_for_update=True)
    stock = db.scalars(
        select(Inventory).where(Inventory.variant_id == variant.id).with_for_update()
    ).all()
    # These would go with the product without an error.
    wanted = select(
        or_(
            select(Favourite).where(Favourite.product_id == product.id).exists(),
            select(StockAlert).where(StockAlert.variant_id == variant.id).exists(),
            select(DiscussionPost)
            .where(DiscussionPost.product_id == product.id)
            .exists(),
        )
    )
    if any(row.held for row in stock) or db.scalar(wanted):
        return False
    try:
        with db.begin_nested():
            db.delete(listing)
            db.flush()
            db.execute(delete(Inventory).where(Inventory.variant_id == variant.id))
            db.delete(variant)
            db.flush()
            db.delete(product)
            db.flush()
            db.execute(delete(Bike).where(Bike.id == product.bike_id))
    except IntegrityError:  # A cart, an order or a stock movement refers to it.
        return False
    return True


def add_bike(db: Session, actor: User, stores: dict[str, int], number: int) -> None:
    slug, grade, percent, note_vi, note_en, checks = bike_seeds[number]
    new = db.execute(
        select(Product, Variant)
        .join(Variant, Variant.product_id == Product.id)
        .where(
            Product.slug == slug,
            Product.lifecycle == "active",
            Variant.archived.is_(False),
            Variant.price_vnd.is_not(None),
        )
        .order_by(Variant.id)
        .limit(1)
    ).one_or_none()
    product, variant = new or (None, None)
    poster = product and variant and catalogue_poster(product, variant.finish)
    if (
        product is None
        or variant is None
        or not (poster and variant.size and variant.finish and variant.price_vnd)
    ):
        raise ShowcaseError(
            "Thiếu xe mới có giá, cỡ, màu và ảnh / "
            f"No new bike with price, size, colour and photo: {slug}"
        )
    vi, en = (
        db.get_one(ProductTranslation, (product.id, locale)).name
        for locale in ("vi", "en")
    )
    write_pre_owned(
        db,
        actor,
        PreOwnedCreate(
            store_id=stores["hanoi" if number == 1 else "hcmc"],
            unit_code=unit_code(number),
            category=product.category,
            brand_code=product.brand_code,
            name_vi=f"Mẫu: {vi}",
            name_en=f"Sample: {en}",
            description_vi="Tin đăng mẫu. Ảnh minh họa từ danh mục xe mới.",
            description_en="Sample listing. The photo is of the new bike.",
            size=variant.size,
            colour=variant.finish,
            price_vnd=variant.price_vnd * percent // 100 // 100_000 * 100_000,
            weight_grams=variant.weight_grams,
            condition_grade=grade,
            condition_vi=f"Mẫu: {note_vi}",
            condition_en=f"Sample: {note_en}",
            inspection_checks=checks,
            publish=True,
        ),
        unit_code(number),
        {"showcase_sample": True, "photos": [{"url": poster}]},
    )


def add_ride(db: Session, actor: User, stores: dict[str, int], number: int) -> None:
    ahead, store, name, about, (minutes, km, level) = ride_seeds[number]
    day = database_time(db).astimezone(local_time).date() + timedelta(days=ahead)
    ride = GroupRide(
        id=sample_id("ride", number),
        store_id=stores[store],
        name_vi=f"Mẫu: {name[0]}",
        name_en=f"Sample: {name[1]}",
        about_vi=f"{about[0]} Đây là lịch mẫu.",
        about_en=f"{about[1]} This is a sample event.",
        starts_at=datetime.combine(day, time(6), local_time),
        minutes=minutes,
        km=km,
        level=level,
        places=12,
    )
    db.add(ride)
    db.flush()
    log(db, actor, "ride.create", ride, None)


def add_ballot(db: Session, actor: User, number: int) -> None:
    name_vi, name_en, intro_vi, intro_en = ballot_seeds[number]
    item = LaunchItem(
        id=sample_id("ballot", number),
        name_vi=f"Mẫu: {name_vi}",
        name_en=f"Sample: {name_en}",
        intro_vi=f"{intro_vi} Bình chọn mẫu, không phải kế hoạch nhập hàng.",
        intro_en=f"{intro_en} Sample ballot only, with no stocking commitment.",
    )
    db.add(item)
    audit_change(
        db,
        actor.id,
        "launch.create",
        subject_id=item.id,
        target=named(item),
        changes=changed(
            None, fields(item, "name_vi", "name_en", "intro_vi", "intro_en")
        ),
    )
    db.flush()
    open_voting(item.id, db, actor)


def over(row: Sample, now: datetime) -> bool:
    if isinstance(row, GroupRide):
        return row.starts_at <= now
    return (
        isinstance(row, LaunchItem)
        and row.outcome is None
        and row.closes_at is not None
        and row.closes_at <= now
    )


def add(db: Session) -> list[str]:
    actor = db.scalar(
        select(User)
        .where(User.role == "admin", User.active.is_(True))
        .order_by(User.id)
        .limit(1)
    )
    if actor is None:
        raise ShowcaseError(
            "Cần quản trị viên đang hoạt động / An active admin is required."
        )
    stores = {store.code: store.id for store in db.scalars(select(Store))}
    if not {"hanoi", "hcmc"} <= stores.keys():
        raise ShowcaseError(
            "Thiếu cửa hàng Hà Nội hoặc TP.HCM / Hanoi or HCMC store is missing."
        )
    now = database_time(db)
    # A ride or ballot that is over and that nobody used is made again with new dates.
    kept = [row for row in present(db) if not (over(row, now) and take_out(db, row))]
    codes = {row.unit_code for row in kept if isinstance(row, PreOwnedBike)}
    ids = {row.id for row in kept}

    bikes = [n for n in range(len(bike_seeds)) if unit_code(n) not in codes]
    outings = [n for n in range(len(ride_seeds)) if sample_id("ride", n) not in ids]
    ballots = [n for n in range(len(ballot_seeds)) if sample_id("ballot", n) not in ids]
    for number in bikes:
        add_bike(db, actor, stores, number)
    for number in outings:
        add_ride(db, actor, stores, number)
    for number in ballots:
        add_ballot(db, actor, number)
    return [
        f"Quản trị viên / Admin {actor.id}",
        (
            f"Đã thêm / Added: {len(bikes)} xe / bikes, "
            f"{len(outings)} lịch đạp / rides, {len(ballots)} bình chọn / ballots."
        ),
    ]


def remove(db: Session) -> list[str]:
    report = []
    for row in present(db):
        name = label(db, row)
        report.append(
            f"Đã xóa / Removed {name}"
            if take_out(db, row)
            else f"Giữ lại, khách đã dùng / Kept, used by a customer {name}"
        )
    return report


def status(db: Session) -> list[str]:
    return [f"Hiện có / Present {label(db, row)}" for row in present(db)]


def main() -> None:
    actions = {"add": add, "remove": remove, "status": status}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=actions)
    action = actions[parser.parse_args().action]
    try:
        # Opening a ballot commits; here that ends a savepoint, not the transaction.
        with (
            database_engine().begin() as connection,
            Session(connection, join_transaction_mode="create_savepoint") as db,
        ):
            db.execute(select(func.pg_advisory_xact_lock(1802056903)))
            report = action(db)
            db.commit()
    except ShowcaseError as error:
        raise SystemExit(str(error)) from None
    except (HTTPException, SQLAlchemyError, ValueError) as error:
        raise SystemExit(
            "Lệnh thất bại, không có thay đổi / Command failed, nothing was changed: "
            f"{error.detail if isinstance(error, HTTPException) else type(error).__name__}"
        ) from None
    print("\n".join(report) or "Không có dữ liệu mẫu / No showcase samples.")


if __name__ == "__main__":
    main()
