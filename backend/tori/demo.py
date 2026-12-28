"""Fill a migrated database with demonstration data, so it can take orders."""

import argparse
import os
import sys
from collections.abc import Mapping
from datetime import date, datetime, time, timedelta
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel, TypeAdapter
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from tori.auth import passwords
from tori.db import database_engine
from tori.journal import photos
from tori.knowledge import refresh, seed_knowledge
from tori.models import (
    DeliveryCoverage,
    DeliveryLocality,
    GroupRide,
    JournalPost,
    Order,
    PickupSlot,
    Product,
    ShippingWeightBand,
    Store,
    User,
    WorkshopDay,
)
from tori.rates import database_time, local_time
from tori.real_catalogue import seed_real_catalogue

catalogue_path = Path(__file__).resolve().parents[1] / "data" / "catalogue-real.json"
weights_path = catalogue_path.with_name("weights.csv")
provinces_path = catalogue_path.with_name("provinces.json")

journal_path = catalogue_path.with_name("journal")
# First articles, each with the product whose photo is its cover.
journal_covers = {
    "chon-co-xe": "giant-escape-disc-2",
    "chon-loai-xe": "canyon-grizl-6",
    "cham-soc-xe-moi": "trek-fx-2-gen-4",
    "chon-mu-bao-hiem": "giant-relay-mips",
}

days_ahead = 28
pickup_windows = ((9, 11), (13, 15), (15, 17))
pickup_capacity = 10
workshop_hours = [[8 * 60, 17 * 60]]
store_provinces = {"hanoi": "ha-noi", "hcmc": "ho-chi-minh"}
# Weight limit in grams, fee in a store's own province, fee elsewhere.
weight_bands = (
    (2_000, 20_000, 35_000),
    (5_000, 30_000, 60_000),
    (30_000, 150_000, 350_000),
)
accounts = (
    ("demo-admin@example.test", "admin", None, "TORI_DEMO_ADMIN_PASSWORD"),
    ("demo-staff-hcmc@example.test", "staff", "hcmc", "TORI_DEMO_STAFF_PASSWORD"),
    ("demo-staff-hanoi@example.test", "staff", "hanoi", "TORI_DEMO_STAFF_PASSWORD"),
    ("demo-customer@example.test", "customer", None, "TORI_DEMO_CUSTOMER_PASSWORD"),
)


class Province(BaseModel):
    code: str
    name_vi: str
    name_en: str
    nearest_store: str


def seed_demo(db: Session) -> int:
    return seed_real_catalogue(db, catalogue_path, weights_path)


def seed_journal(db: Session) -> int:
    """Publish the first articles. A slug already there is left as it is."""
    added = 0
    for slug, product in journal_covers.items():
        copy: dict[str, str] = {}
        for locale in ("vi", "en"):
            text = (journal_path / f"{slug}.{locale}.md").read_text(encoding="utf-8")
            title, description, body = text.split("\n\n", 2)
            copy[f"title_{locale}"] = title.removeprefix("# ")
            copy[f"description_{locale}"] = description
            copy[f"body_{locale}"] = body.strip()
        product_id = db.scalar(select(Product.id).where(Product.slug == product))
        cover = photos(db, {product_id})[:1] if product_id is not None else []
        created = db.scalar(
            insert(JournalPost)
            .values(
                slug=slug,
                state="published",
                published_at=func.now(),
                cover_product_id=cover[0].product_id if cover else None,
                cover_url=cover[0].url if cover else None,
                **copy,
            )
            .on_conflict_do_nothing(index_elements=[JournalPost.slug])
            .returning(JournalPost.slug)
        )
        added += created is not None
    return added


def seed_delivery(db: Session, stores: dict[str, int]) -> int:
    added = 0
    for province in TypeAdapter(list[Province]).validate_json(
        provinces_path.read_bytes()
    ):
        created = db.scalar(
            insert(DeliveryLocality)
            .values(
                code=province.code, name_vi=province.name_vi, name_en=province.name_en
            )
            .on_conflict_do_nothing()
            .returning(DeliveryLocality.code)
        )
        if created is None:
            continue
        added += 1
        db.add_all(
            DeliveryCoverage(
                locality=province.code,
                store_id=store_id,
                lead_days=1
                if store_provinces[store] == province.code
                else 3
                if store == province.nearest_store
                else 5,
            )
            for store, store_id in stores.items()
        )
        db.add_all(
            ShippingWeightBand(
                locality=province.code,
                max_weight_grams=grams,
                fee_vnd=near if province.code in store_provinces.values() else far,
            )
            for grams, near, far in weight_bands
        )
    return added


def seed_calendar(db: Session, stores: dict[str, int]) -> int:
    today = database_time(db).astimezone(local_time).date()
    added = 0
    for store_id in stores.values():
        planned = {
            start.astimezone(local_time).date()
            for start in db.scalars(
                select(PickupSlot.starts_at).where(PickupSlot.store_id == store_id)
            )
        }
        for day in (today + timedelta(days=ahead) for ahead in range(days_ahead)):
            db.execute(
                insert(WorkshopDay)
                .values(store_id=store_id, day=day, intervals=workshop_hours)
                .on_conflict_do_nothing()
            )
            if day in planned:
                continue
            for opens, closes in pickup_windows:
                db.add(
                    PickupSlot(
                        store_id=store_id,
                        starts_at=datetime.combine(day, time(opens), local_time),
                        ends_at=datetime.combine(day, time(closes), local_time),
                        capacity=pickup_capacity,
                    )
                )
                added += 1
    return added


# Days from today, store, then the words.
rides = (
    (
        6,
        "hcmc",
        ("Vòng sông sáng sớm", "Early river loop"),
        (
            "Đạp chậm dọc sông, nghỉ một lần uống nước. Xe nào đi cũng được.",
            "An unhurried ride by the river with one stop for water. Any bike will do.",
        ),
        (90, 20, "easy"),
    ),
    (
        10,
        "hanoi",
        ("Quanh Hồ Tây", "Around West Lake"),
        (
            "Một vòng hồ lúc trời mát, giữ tốc độ đều.",
            "One lap of the lake in the cool of the morning at a steady pace.",
        ),
        (75, 17, "easy"),
    ),
    (
        20,
        "hcmc",
        ("Đường dài cuối tuần", "Weekend long ride"),
        (
            "Quãng đường dài, mang theo hai bình nước và ruột dự phòng.",
            "A long distance: bring two bottles and a spare tube.",
        ),
        (210, 65, "hard"),
    ),
)


def seed_rides(db: Session, stores: dict[str, int]) -> int:
    """A ride already added keeps its date, so loading again adds nothing."""
    today = database_time(db).astimezone(local_time).date()
    added = 0
    for number, (ahead, store, name, about, facts) in enumerate(rides):
        minutes, km, level = facts
        created = db.scalar(
            insert(GroupRide)
            .values(
                id=uuid5(NAMESPACE_URL, f"tori:demo-ride:{number}"),
                store_id=stores[store],
                name_vi=name[0],
                name_en=name[1],
                about_vi=about[0],
                about_en=about[1],
                starts_at=datetime.combine(
                    today + timedelta(days=ahead), time(6), local_time
                ),
                minutes=minutes,
                km=km,
                level=level,
                places=12,
            )
            .on_conflict_do_nothing()
            .returning(GroupRide.id)
        )
        added += created is not None
    return added


def seed_accounts(
    db: Session, stores: dict[str, int], environment: Mapping[str, str]
) -> list[str]:
    report = []
    for email, role, store, variable in accounts:
        password = environment.get(variable, "")
        if not password:
            report.append(f"{email}: skipped, set {variable} to create it")
            continue
        if not 12 <= len(password) <= 256:
            raise ValueError(f"{variable} must have 12 to 256 characters")
        created = db.scalar(
            insert(User)
            .values(
                email=email,
                password_hash=passwords.hash(password),
                email_verified_at=func.clock_timestamp(),
                role=role,
                store_id=stores[store] if store is not None else None,
            )
            .on_conflict_do_nothing()
            .returning(User.id)
        )
        report.append(
            f"{email}: created"
            if created is not None
            else f"{email}: already there, password unchanged"
        )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--allow-orders",
        action="store_true",
        help="add demonstration data to a database that already has orders",
    )
    parser.add_argument(
        "--journal-only",
        action="store_true",
        help="add only the missing journal articles, safe on a database with orders",
    )
    parser.add_argument(
        "--answers-only",
        action="store_true",
        help="load only the answers of the assistant, safe on a database with orders",
    )
    parser.add_argument(
        "--activity",
        action="store_true",
        help="add labelled demo orders, workshop bookings and stock receipts once",
    )
    parser.add_argument(
        "--desk-samples",
        action="store_true",
        help="after --activity, on a local demo only: open returns, visits and "
        "made-up fit evidence for the staff desk; needs --local-only",
    )
    parser.add_argument(
        "--local-only",
        action="store_true",
        help="with --desk-samples: confirm that this is no public shop",
    )
    parser.add_argument(
        "--until",
        type=date.fromisoformat,
        help="with --activity: the day the history ends, YYYY-MM-DD (default today)",
    )
    parser.add_argument(
        "--seed", type=int, default=2026, help="with --activity: the random seed"
    )
    parser.add_argument(
        "--orders",
        type=int,
        choices=range(1, 501),
        metavar="1-500",
        default=400,
        help="with --activity: the size of the history in orders",
    )
    args = parser.parse_args()
    if args.desk_samples:
        # A public demo shop looks the same in the database: only a person can tell.
        if not args.local_only:
            parser.error("--desk-samples needs --local-only: never on a public shop")
        from tori.demo_activity import real_rows
        from tori.demo_desk import seed_desk

        with Session(database_engine()) as db, db.begin():
            if found := real_rows(db):
                raise SystemExit(
                    f"This database has {found} of real customers, so nothing was "
                    "changed."
                )
            pairs, bikes = seed_desk(db)
        print(
            f"Demonstration data only: added {pairs} fit pairs nobody measured, and "
            f"{bikes} bikes with a workshop visit and an open return."
        )
        return
    if args.activity:
        from tori.demo_activity import real_rows, seed_activity

        with Session(database_engine()) as db:
            if not args.allow_orders and (found := real_rows(db)):
                raise SystemExit(
                    f"This database has {found} of real customers, so nothing was "
                    "changed. Use --allow-orders to add the demo activity anyway."
                )
        added, stuck, taken, full = seed_activity(
            database_engine(), args.until, args.seed, args.orders
        )
        print("Demonstration data only: demo customers, orders and bookings.")
        print(
            f"Added {added['orders']} orders, {added['bookings']} workshop bookings, "
            f"{added['stock_moves']} stock receipts."
        )
        print(
            f"Added {added['handovers']} bike handovers, {added['repairs']} repairs "
            f"({added['repair_payments']} of them paid), "
            f"{added['warranties']} warranty requests, {added['chats']} support chats, "
            f"{added['trade_ins']} trade-ins, {added['reviews']} sample reviews."
        )
        print(f"Added {added['view_days']} days of simulated product views.")
        if added["resumed"]:
            print(f"Finished {added['resumed']} half-done orders.")
        if added["expired"]:
            print(
                f"The server voided {added['expired']} half-done orders at their "
                "deadline and gave their stock back; they stay void."
            )
        if stuck:
            print(
                "Warning: these demo items did not reach their planned state: "
                + ", ".join(stuck),
                file=sys.stderr,
            )
        if taken:
            print(
                "Warning: rows the seed did not make already use these keys, "
                "so they were skipped: " + ", ".join(taken),
                file=sys.stderr,
            )
        if full:
            print(
                "Warning: the workshop time of these bookings is full or closed, "
                "so they were skipped: " + ", ".join(full),
                file=sys.stderr,
            )
        if stuck or taken or full:
            raise SystemExit(1)
        return
    if args.journal_only:
        with Session(database_engine()) as db, db.begin():
            articles = seed_journal(db)
            refresh(db)
        print(f"Added {articles} journal articles.")
        return
    if args.answers_only:
        with Session(database_engine()) as db, db.begin():
            answers = seed_knowledge(db)
        print(f"Loaded {answers} answers for the assistant.")
        return
    with Session(database_engine()) as db, db.begin():
        if not args.allow_orders and db.scalar(select(Order.id).limit(1)) is not None:
            raise SystemExit(
                "This database has orders, so nothing was changed. "
                "Use --allow-orders to add missing demonstration data anyway."
            )
        products = seed_demo(db)
        stores = {
            store.code: store.id
            for store in db.scalars(
                select(Store).where(Store.code.in_(store_provinces))
            )
        }
        articles = seed_journal(db)
        answers = seed_knowledge(db)
        areas = seed_delivery(db, stores)
        slots = seed_calendar(db, stores)
        outings = seed_rides(db, stores)
        try:
            report = seed_accounts(db, stores, os.environ)
        except ValueError as error:
            raise SystemExit(f"{error}. Nothing was changed.") from None
    print("Demonstration data only: stock, fees, times and accounts are not real.")
    print(f"Added {products} products, {areas} delivery areas, {slots} pickup times.")
    print(f"Added {articles} journal articles.")
    print(f"Added {outings} group rides.")
    print(f"Loaded {answers} answers for the assistant.")
    print("\n".join(report))


if __name__ == "__main__":
    main()
