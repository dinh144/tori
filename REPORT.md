# Weak tests in the backend (`dinh144/small-follow-ups`, a801ac4)

**No fault found in the shop itself: all 12 new tests pass on the present code.** They cover faults that today's tests would let through.
I generated 4691 small code faults ("mutations") in 28 modules and ran 2636 of them, in 22 modules: 1536 were caught, 638 survived every test I ran that reaches the line, 462 survived only a part of those tests (not proven gaps). Another 49 sit on lines that no test runs. Many survivors are harmless, because a second check or a database rule does the same job.
Every row below survived all of those tests, or sits on a line no test runs. **T1-T12** = test below; † = I also wrote and proved a test, left out for length.

## Surviving mutations by severity

| Severity | Where (`backend/tori/`) | Check removed or changed | What would go wrong |
|---|---|---|---|
| Critical | `auth.py:409` | provider or subject in the Google/Facebook lookup | a person is signed in to someone else's account (T1) |
| Critical | `auth.py:353`, `checkout.py:285` | session expiry | an expired session keeps working, for customers and staff (T2) |
| Critical | `order_access.py:107,108` | order and expiry of a mailed link | one order link opens every order, for ever (T3) |
| Critical | `aftercare.py:262` | "already collected" on cancel | customer keeps the bike and gets a full refund (T4) |
| Critical | `aftercare.py:245-247` | "parcel can still be cancelled" | refund and restock of goods already on the road (T5) |
| High | `order_access.py:65` | order belongs to a guest | whoever reads the contact mailbox can claim an account's order (T6) |
| High | `after_sale.py:346,403,443,460-462,517,521` | owner or store of trade-ins and photos | customers and other stores see or take private photos and requests (T7) |
| High | `orders.py:1132,1133` | points and trade-in returned when a cash order expires | customer loses points or credit. `test_rewards.py:574` hides it: it calls `sync_rewards` itself before it checks (T8) |
| High | `refunds.py:159,171,188,190` | refund worker's lease | a refund stays stuck after a crash, or a replaced worker still sends (T9) |
| High | `aftercare.py:299`, `fulfilment.py:1179,1189` | transfer state | cancelled goods, already for sale again, are still sent to the other store (T10) |
| High | `booking_api.py:795,841` | free time on a move; no-show before a correction | visits outside opening hours or double-booked; full refund for a visit still booked (T11) |
| High | `discounts.py:75` | end date compared with the time | every code that has an end date is refused, also before that date (T12) |
| High | `booking_api.py:778` | cancel only before the start | a missed visit gets 100 % back instead of 70 % |
| High | `orders.py:1102,1290` † | order of the parcel on cash expiry; credit returned after a late payment | another customer's parcel is cancelled; the trade-in credit is lost |
| Medium | `fulfilment.py:1031,1042-1048` † | admin only; slot in use | store staff edit slots; a booked pickup slot is closed or moved |
| Medium | `fulfilment.py:1100,1262`, `1138` † | unfinished workshop work; parcel sent before "delivered" | goods leave too early; return period and points start too early |
| Medium | `booking_api.py:260-266` †, `checkout.py:655,656` † | edit of an existing workshop day; new quantity of a cart line (both never run) | hours are cut under a booking; the cart keeps the old quantity |
| Medium | `refunds.py:67`, `58-60`, `93`, `390-393` † | payment of a disputed refund; Stripe record that does not match (93, 390-393 never run) | a dispute blocks all customers' refunds until the next check; a wrong record settles a refund or stays hidden |
| Medium | `order_access.py:93,137,143` † | order or token on revoke and redeem | opening one link ends the links of all other orders |
| Medium | `payments.py:164,175` | recovery of a leased Stripe event | an event is lost after a worker crash |
| Medium | `rewards.py:187` | points debt | a debt on lapsed points disappears |
| Medium | `after_sale.py:389,548` † | open-request limit; declined is final | unlimited requests; a declined trade-in is quoted again |
| Low | `cash.py:160`, `exchange.py:16,23` †, `booking_api.py:330,331` | cash deadline; currency and zero check of the rate; no-show fee shown | late cash is taken; a wrong rate is stored; the page shows no fee |

## The 12 tests
Add each block to the end of the named file in `backend/tests/`, then run `ruff format` (blank lines are cut here). Each test failed on its mutations. The five files with these tests: 220 passed; ruff and mypy are clean.

`test_auth.py`: T1, T2. Import `oauth_user` from `tori.auth`.
```python
def test_a_provider_identity_opens_only_its_own_account(account: tuple[str, TestClient]) -> None:
    one, two = f"{account[0]}-1", f"{account[0]}-2"
    with Session(database_engine()) as db:
        owners = {}
        for key in (("google", one), ("google", two), ("facebook", one)):
            user = User(email=f"{uuid4().hex}@example.test")
            db.add(user)
            db.flush()
            db.add(Identity(provider=key[0], subject=key[1], user_id=user.id))
            owners[key] = user
        db.flush()
        assert all(oauth_user(db, *key) is user for key, user in owners.items())
        assert oauth_user(db, "facebook", two) is None
def test_an_expired_session_opens_nothing(account: tuple[str, TestClient]) -> None:
    email, client = account
    assert sign_in(client, email, "test-password").status_code == 200
    paths = ("/api/me", "/api/me/orders")
    assert [client.get(path).status_code for path in paths] == [200, 200]
    with Session(database_engine()) as db, db.begin():
        user_id = db.scalars(select(User.id).where(User.email == email)).one()
        mine = select(LoginSession).where(LoginSession.user_id == user_id)
        db.scalars(mine).one().expires_at = datetime.now(UTC)
    assert [client.get(path).status_code for path in paths] == [401, 401]
```

`test_after_sale.py`: T3, T6, T7, T8. Import `MailProof` from `tori.models` and `expire_due` from `tori.orders`.
```python
def test_an_order_link_opens_only_its_own_order_until_it_expires(shop: Shop) -> None:
    buyer, _, sku, stores = shop
    with TestClient(app, base_url=origin) as guest, TestClient(app) as link:
        link.base_url = guest.base_url
        mine, other = (card_order(who, sku, stores[0]) for who in (guest, buyer))
        order_link(link, mine)
        assert link.get(f"/api/orders/{mine}").status_code == 200
        assert link.get(f"/api/orders/{other}").status_code == 404
        with Session(database_engine()) as db, db.begin():
            for grant in db.scalars(select(OrderAccessGrant)):
                grant.expires_at = database_time(db)
        assert link.get(f"/api/orders/{mine}").status_code == 404
def test_the_contact_mailbox_cannot_claim_an_order_of_an_account(shop: Shop) -> None:
    buyer, _, sku, stores = shop
    order_id = card_order(buyer, sku, stores[0])
    ask = {"email": "buyer@example.test", "order_id": str(order_id)}
    with TestClient(app, base_url=origin, client=(sku, 5001)) as other:
        sign_in(other)
        for path in ("/api/order-access", "/api/order-claims/request"):
            assert other.post(path, headers=headers, json=ask).status_code == 202
    with Session(database_engine()) as db:
        sent = select(MailProof.id).where(MailProof.order_id == order_id)
        assert db.scalars(sent).all() == []
def test_trade_ins_and_photos_stay_with_their_owner_and_store(shop: Shop) -> None:
    from test_admin import png
    ann, desk, sku, (near, far) = shop
    ask = {"store_id": near, "bike": "Old bike", "condition": "Good"}
    rows = []
    with TestClient(app, base_url=origin, client=(f"ben-{sku}", 5000)) as ben:
        sign_in(ben)
        for who in (ann, ben, ben):
            up = who.post("/api/trade-in-photos", headers=headers, content=png())
            rows.append(up.json()["id"])
        for i, who in enumerate((ann, ben)):
            body = {**ask, "photo_ids": [rows[i]]}
            made = who.post("/api/trade-ins", headers=cash_headers("k"), json=body)
            assert made.json()["photo_ids"] == [rows[i]], made.text
            rows.append(made.json()["id"])
    a_photo, b_photo, b_spare, a_id, b_id = rows
    assert [row["id"] for row in ann.get("/api/me/trade-ins").json()] == [a_id]
    for trade, photo in ((b_id, b_photo), (a_id, b_photo), (b_id, a_photo)):
        assert ann.get(f"/api/trade-ins/{trade}/photos/{photo}").status_code == 404
    body = {**ask, "photo_ids": [b_spare]}
    stolen = ann.post("/api/trade-ins", headers=cash_headers("s"), json=body)
    assert stolen.status_code == 409
    path = f"/api/admin/trade-ins/{a_id}/photos"
    assert desk.get(f"{path}/{a_photo}").status_code == 200
    assert desk.get(f"{path}/{b_photo}").status_code == 404
    with TestClient(app, base_url=origin) as far_desk:
        staff_login(far_desk, far)
        assert far_desk.get(f"{path}/{a_photo}").status_code == 404
@pytest.mark.parametrize("paid_with", ["reward_points", "trade_in_id"])
def test_an_expired_cash_order_gives_back_points_and_credit(shop: Shop, paid_with: str) -> None:
    buyer, _, sku, stores = shop
    test_rewards.grant(sku, 2_000)
    credit = quoted_credit(sku, stores[0], 1_000_000)
    cash = {"payment_method": "cash_pickup"}
    terms: dict[str, int | str] = {
        **cash,
        "pickup_store_id": stores[0],
        "pickup_slot_id": pickup_slot(stores[0]),
        paid_with: 1_500 if paid_with == "reward_points" else str(credit),
    }
    body = {**pay_request(buyer, sku, 1, **terms), **cash}
    placed = buyer.post("/api/orders", headers=cash_headers("late"), json=body)
    order_id = UUID(placed.json()["order_id"])
    held = (test_rewards.points(buyer), credit_order(credit))
    assert held in ((500, None), (2_000, order_id))
    test_checkout.make_overdue(order_id)
    expire_due(database_engine(), limit=None)
    # Do not call sync_rewards here: it would repair what this test checks.
    assert (test_rewards.points(buyer), credit_order(credit)) == (2_000, None)
```

`test_checkout.py`: T4, T5, T10, T11. No new import.
```python
def test_a_collected_order_cannot_be_cancelled_for_a_refund(checkout_data: tuple[TestClient, str, list[int]]) -> None:
    client, sku, (store, _) = checkout_data
    where = {"pickup_store_id": store, "pickup_slot_id": pickup_slot(store)}
    key = {**headers, "Idempotency-Key": "taken"}
    body = pay_request(client, sku, 1, **where)
    order_id = client.post("/api/orders", headers=key, json=body).json()["order_id"]
    path = f"/api/orders/{order_id}"
    with Session(database_engine()) as db, db.begin():
        decide_capture(db, UUID(order_id), uuid4().hex, 6_500_125, "VND")
        db.get_one(Appointment, UUID(order_id)).state = "collected"
    cancel = {"revision": client.get(path).json()["revision"]}
    refused = client.post(f"{path}/cancel", headers=key, json=cancel)
    assert refused.status_code == 409, refused.text
    assert client.get(path).json()["refunds"] == []
def test_a_sent_parcel_cannot_be_cancelled_for_a_refund(checkout_data: tuple[TestClient, str, list[int]]) -> None:
    client, sku, stores = checkout_data
    order_id = create_paid_split_delivery(client, sku, stores)
    with Session(database_engine()) as db, db.begin():
        rows = select(Shipment).where(Shipment.order_id == order_id)
        sent, waiting = db.scalars(rows)
        sent.status, sent.shipped_at = "shipped", database_time(db)
        ids = [str(sent.id), str(waiting.id)]
    before = client.get(f"/api/orders/{order_id}").json()
    for chosen in (ids[:1], ids, [ids[1], ids[1]], []):
        refused = client.post(
            f"/api/orders/{order_id}/cancel",
            headers={**headers, "Idempotency-Key": uuid4().hex},
            json={"revision": before["revision"], "shipment_ids": chosen},
        )
        assert refused.status_code == 409, refused.text
    after = client.get(f"/api/orders/{order_id}").json()
    assert (after["refunds"], after["shipments"]) == ([], before["shipments"])
def test_a_cancelled_transfer_cannot_be_sent(checkout_data: tuple[TestClient, str, list[int]]) -> None:
    client, sku, stores = checkout_data
    body = pay_request(client, sku, 2, pickup_store_id=stores[0])
    key = {**headers, "Idempotency-Key": "move"}
    order_id = client.post("/api/orders", headers=key, json=body).json()["order_id"]
    with Session(database_engine()) as db, db.begin():
        decide_capture(db, UUID(order_id), uuid4().hex, 13_000_250, "VND")
    detail = client.get(f"/api/orders/{order_id}").json()
    move = f"/api/admin/orders/{order_id}/transfers/{detail['transfers'][0]['id']}"
    with TestClient(app, base_url=origin) as admin:
        staff_login(admin, None)
        assert admin.post(f"{move}/receive", headers=headers).status_code == 409
        cancel = {"revision": detail["revision"]}
        done = client.post(f"/api/orders/{order_id}/cancel", headers=key, json=cancel)
        assert done.status_code == 200, done.text
        assert admin.post(f"{move}/dispatch", headers=headers).status_code == 409
def test_a_paid_visit_needs_open_hours_to_move_and_a_no_show_to_be_corrected(checkout_data: tuple[TestClient, str, list[int]]) -> None:
    order_id, start, amount = pay_mixed_workshop(checkout_data)
    with Session(database_engine()) as db, db.begin():
        decide_capture(db, order_id, uuid4().hex, amount, "VND")
        visit = db.scalars(select(Booking).where(Booking.order_id == order_id)).one()
        path = f"bookings/{visit.id}"
    early = {"revision": 2, "starts_at": (start - timedelta(minutes=30)).isoformat()}
    moved = checkout_data[0].post(
        f"/api/{path}/reschedule", headers=headers, json=early
    )
    assert moved.json()["detail"]["code"] == "workshop_unavailable"
    with TestClient(app, base_url=origin) as admin:
        staff_login(admin, None)
        body = {"revision": 2, "reason": "Wrong button"}
        fixed = admin.post(f"/api/admin/{path}/correct", headers=headers, json=body)
        assert fixed.json()["detail"]["code"] == "booking_correction_unavailable"
```

`test_payment_recovery.py`: T9. No new import.
```python
def test_a_killed_refund_worker_loses_its_lease_and_may_not_send(checkout_data: Data) -> None:
    provider, engine = RefundProvider(), database_engine()
    intent, [refund_id] = refund_for(checkout_data, price)
    charge = provider.check_charge(intent)
    killed = lease_refund(engine, refund_id)
    assert killed is not None and lease_refund(engine, refund_id) is None
    with Session(engine) as db, db.begin():
        db.get_one(Payment, killed.order_id).refund_lease_until = database_time(db)
    assert prepare_submission(engine, killed, charge) is None
    second = lease_refund(engine, refund_id)
    assert second is not None
    assert prepare_submission(engine, killed, charge) is None
    assert prepare_submission(engine, second, charge) is not None
```

`test_checkout_math.py`: T12. Import `timedelta` from `datetime`.
```python
def test_a_code_with_an_end_date_works_until_its_end() -> None:
    start, second = datetime(2026, 12, 1, tzinfo=UTC), timedelta(seconds=1)
    end = start + timedelta(days=30)
    code = DiscountCode(code="XMAS", kind="percent", value=1_000, revision=1)
    code.active, code.starts_at, code.ends_at = True, start, end
    terms = DiscountTerms(DiscountPolicy(cap_bps=10_000), [code])
    for now in (start, end - second):
        assert discount_total(terms, now, 100_000, 100_000, None)[0] == 10_000
    for now in (start - second, end):
        with pytest.raises(HTTPException):
            discount_total(terms, now, 100_000, 100_000, None)
```

## What I did not check
- Mutations in `support`, `warranty`, `repair`, `staff_desk`, `stripe_adapter`, `return_photos`, `admin_audit` and `account`; no run of the generated ones in `warranty`, `repair` and `staff_desk`.
- Row locks (a removed lock is seldom visible in a test), limits in request models, `require_origin` on routes, frontend and mobile. `orders.py:567` (lock on a trade-in credit) did survive its race test. Of the 90 full survivors in `handover.py` I read only the list.
- Tests in files named demo, assistant, photos or journal ran only in the first full run (1,160 passed), not against mutations.
- `AGENTS.md` does not exist on this branch or on `main`; I followed `README.md` and `CONTRIBUTING.md`.
