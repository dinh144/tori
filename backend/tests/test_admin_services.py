import os
from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from tori.auth import passwords
from tori.db import database_engine
from tori.main import app
from tori.models import Assessment, Booking, Service, Store, User, WorkshopDay

pytestmark = pytest.mark.skipif(
    "TORI_TEST_DATABASE_URL" not in os.environ,
    reason="Set TORI_TEST_DATABASE_URL to a migrated disposable PostgreSQL database",
)

origin = "https://tori.test"
local_tz = timezone(timedelta(hours=7))


@pytest.fixture
def service_workspace(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[str, str, int, date]]:
    monkeypatch.setenv("DATABASE_URL", os.environ["TORI_TEST_DATABASE_URL"])
    monkeypatch.setenv("APP_ORIGIN", origin)
    unique = uuid4().hex
    code = f"svc-{unique[:10]}"
    with Session(database_engine()) as db:
        hanoi = db.scalar(select(Store.id).where(Store.code == "hanoi"))
        assert hanoi is not None
        # Sau mọi WorkshopDay sẵn có: ngày của test khác có thể còn Booking.
        last = db.scalar(select(func.max(WorkshopDay.day))) or date(2031, 1, 1)
        day = max(last, date(2031, 1, 1)) + timedelta(days=1)
        db.add_all(
            User(
                email=f"{unique}-{role}@example.test",
                password_hash=passwords.hash("test-password"),
                role=role,
                store_id=hanoi if role == "staff" else None,
            )
            for role in ("admin", "staff")
        )
        db.commit()
    try:
        yield unique, code, hanoi, day
    finally:
        # Xóa theo đúng thứ tự khóa ngoại: Booking -> WorkshopDay -> Service -> User
        with Session(database_engine()) as db:
            db.execute(delete(Booking).where(Booking.service_code == code))
            db.execute(
                delete(WorkshopDay).where(
                    WorkshopDay.store_id == hanoi,
                    WorkshopDay.day == day,
                )
            )
            db.execute(delete(Service).where(Service.code == code))
            db.execute(delete(User).where(User.email.startswith(unique)))
            db.commit()


def sign_in(client: TestClient, unique: str, role: str) -> None:
    response = client.post(
        "/api/auth/login",
        json={"email": f"{unique}-{role}@example.test", "password": "test-password"},
        headers={"Origin": origin},
    )
    assert response.status_code == 200


def valid_payload(
    revision: int,
    *,
    name_vi: str = "Bảo dưỡng phanh",
    name_en: str = "Brake tune",
    minutes: int = 45,
    price_vnd: int = 250_000,
    active: bool = True,
    assessment: bool = False,
) -> dict[str, object]:
    return {
        "name_vi": name_vi,
        "name_en": name_en,
        "minutes": minutes,
        "price_vnd": price_vnd,
        "active": active,
        "assessment": assessment,
        "revision": revision,
    }


def test_staff_cannot_access_service_admin_endpoints(
    service_workspace: tuple[str, str, int, date],
) -> None:
    unique, code, _, _ = service_workspace
    client = TestClient(app, base_url=origin, client=(unique, 5000))
    headers = {"Origin": origin}
    sign_in(client, unique, "staff")

    assert client.get("/api/admin/services").status_code == 403
    assert (
        client.put(
            f"/api/admin/services/{code}",
            json=valid_payload(0),
            headers=headers,
        ).status_code
        == 403
    )


def test_admin_create_update_and_stale_revision_returns_409(
    service_workspace: tuple[str, str, int, date],
) -> None:
    unique, code, _, _ = service_workspace
    client = TestClient(app, base_url=origin, client=(unique, 5000))
    headers = {"Origin": origin}
    sign_in(client, unique, "admin")

    created = client.put(
        f"/api/admin/services/{code}",
        json=valid_payload(0, price_vnd=250_000),
        headers=headers,
    )
    assert created.status_code == 200, created.text
    assert created.json()["revision"] == 1
    assert created.json()["active"] is True

    updated = client.put(
        f"/api/admin/services/{code}",
        json=valid_payload(1, name_vi="Bảo dưỡng tổng quát", price_vnd=350_000),
        headers=headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["revision"] == 2

    stale = client.put(
        f"/api/admin/services/{code}",
        json=valid_payload(1, price_vnd=999_000),
        headers=headers,
    )
    assert stale.status_code == 409, stale.text
    assert stale.json()["detail"] == {"code": "service_changed", "revision": 2}

    rows = client.get("/api/admin/services")
    assert rows.status_code == 200
    saved = next(row for row in rows.json() if row["code"] == code)
    assert saved["revision"] == 2
    assert saved["price_vnd"] == 350_000
    assert saved["name_vi"] == "Bảo dưỡng tổng quát"


def test_invalid_service_payloads_return_422(
    service_workspace: tuple[str, str, int, date],
) -> None:
    unique, code, _, _ = service_workspace
    client = TestClient(app, base_url=origin, client=(unique, 5000))
    headers = {"Origin": origin}
    sign_in(client, unique, "admin")

    # Không chia hết cho 15 phút
    assert (
        client.put(
            f"/api/admin/services/{code}",
            json=valid_payload(0, minutes=20),
            headers=headers,
        ).status_code
        == 422
    )
    # Vượt quá 240 phút
    assert (
        client.put(
            f"/api/admin/services/{code}",
            json=valid_payload(0, minutes=300),
            headers=headers,
        ).status_code
        == 422
    )
    # Tên rỗng sau khi trim
    assert (
        client.put(
            f"/api/admin/services/{code}",
            json=valid_payload(0, name_vi="   "),
            headers=headers,
        ).status_code
        == 422
    )
    # repair-assessment không được đặt giá > 0 hoặc bỏ cờ assessment
    rows = client.get("/api/admin/services").json()
    assessment = next(row for row in rows if row["code"] == "repair-assessment")
    assert (
        client.put(
            "/api/admin/services/repair-assessment",
            json=valid_payload(
                assessment["revision"],
                price_vnd=100_000,
                assessment=True,
            ),
            headers=headers,
        ).status_code
        == 422
    )
    assert (
        client.put(
            "/api/admin/services/repair-assessment",
            json=valid_payload(
                assessment["revision"],
                price_vnd=0,
                assessment=False,
            ),
            headers=headers,
        ).status_code
        == 422
    )


@pytest.mark.parametrize(
    "code", ["repair-assessment", "test-ride", "first-year-service"]
)
def test_free_visits_stay_free(
    service_workspace: tuple[str, str, int, date], code: str
) -> None:
    unique, _, _, _ = service_workspace
    client = TestClient(app, base_url=origin, client=(unique, 5000))
    sign_in(client, unique, "admin")
    rows = client.get("/api/admin/services").json()
    [row] = [row for row in rows if row["code"] == code]
    # A paid test ride would be on sale in the cart while its own page refuses it.
    paid = client.put(
        f"/api/admin/services/{code}",
        json=valid_payload(row["revision"], price_vnd=100_000, assessment=False),
        headers={"Origin": origin},
    )
    assert paid.status_code == 422, paid.text
    assert paid.json()["detail"][0]["loc"] == ["body", "assessment"]


def test_deactivated_service_cannot_be_booked_and_keeps_old_booking_price(
    service_workspace: tuple[str, str, int, date],
) -> None:
    unique, code, hanoi, day = service_workspace
    client = TestClient(app, base_url=origin, client=(unique, 5000))
    headers = {"Origin": origin}
    sign_in(client, unique, "admin")

    # 1. Tạo dịch vụ mới với giá cũ 250.000đ, thời lượng 45 phút
    created = client.put(
        f"/api/admin/services/{code}",
        json=valid_payload(
            0,
            name_vi="Cân vành cũ",
            name_en="Old wheel true",
            minutes=45,
            price_vnd=250_000,
            active=True,
        ),
        headers=headers,
    )
    assert created.status_code == 200

    # 2. Mở lịch xưởng và tạo 1 lịch hẹn cũ ghi nhận đúng giá 250.000đ
    starts_at = datetime(day.year, day.month, day.day, 8, 0, tzinfo=local_tz)
    ends_at = starts_at + timedelta(minutes=45)
    booking_id: UUID = uuid4()
    with Session(database_engine()) as db:
        db.add(WorkshopDay(store_id=hanoi, day=day, intervals=[[480, 600]]))
        db.flush()
        db.add(
            Booking(
                id=booking_id,
                service_code=code,
                service_revision=1,
                name="Old wheel true",
                store_id=hanoi,
                day=day,
                starts_at=starts_at,
                ends_at=ends_at,
                state="booked",
                gross_minor=250_000,
                discount_minor=0,
                net_minor=250_000,
                policy={},
            )
        )
        db.commit()

    # Khi còn bật: khách thấy trong /api/services và xem được khung giờ trống
    public_before = client.get("/api/services").json()["services"]
    assert any(item["code"] == code for item in public_before)
    avail_before = client.get(
        f"/api/workshop/availability?store_id={hanoi}&day={day}&service={code}"
    )
    assert avail_before.status_code == 200

    # 3. Admin đổi giá lên 400.000đ, đổi tên và tắt dịch vụ (active=False)
    deactivated = client.put(
        f"/api/admin/services/{code}",
        json=valid_payload(
            1,
            name_vi="Cân vành mới",
            name_en="New wheel true",
            minutes=60,
            price_vnd=400_000,
            active=False,
        ),
        headers=headers,
    )
    assert deactivated.status_code == 200
    assert deactivated.json()["active"] is False

    # 4. Dịch vụ đã tắt biến mất khỏi /api/services và không đặt mới được
    public_after = client.get("/api/services").json()["services"]
    assert all(item["code"] != code for item in public_after)
    avail_after = client.get(
        f"/api/workshop/availability?store_id={hanoi}&day={day}&service={code}"
    )
    assert avail_after.status_code == 404
    assert avail_after.json()["detail"] == {"code": "service_unavailable"}

    # 5. Lịch hẹn cũ vẫn tồn tại và giữ nguyên giá cũ, tên cũ, thời lượng cũ
    with Session(database_engine()) as db:
        old_booking = db.get_one(Booking, booking_id)
        assert old_booking.gross_minor == 250_000
        assert old_booking.net_minor == 250_000
        assert old_booking.name == "Old wheel true"
        assert old_booking.ends_at == ends_at


def test_deactivated_assessment_cannot_be_booked(
    service_workspace: tuple[str, str, int, date],
) -> None:
    unique, _, hanoi, day = service_workspace
    admin_client = TestClient(app, base_url=origin, client=(unique, 5000))
    guest_client = TestClient(app, base_url=origin, client=(f"{unique}-guest", 5001))
    headers = {"Origin": origin}
    sign_in(admin_client, unique, "admin")

    with Session(database_engine()) as db:
        db.add(WorkshopDay(store_id=hanoi, day=day, intervals=[[480, 540]]))
        db.commit()

    rows = admin_client.get("/api/admin/services").json()
    original = next(row for row in rows if row["code"] == "repair-assessment")
    avail = guest_client.get(
        f"/api/workshop/availability?store_id={hanoi}&day={day}&service=repair-assessment"
    )
    assert avail.status_code == 200
    first_slot = avail.json()["starts_at"][0]

    try:
        turned_off = admin_client.put(
            "/api/admin/services/repair-assessment",
            json=valid_payload(
                original["revision"],
                name_vi=original["name_vi"],
                name_en=original["name_en"],
                minutes=original["minutes"],
                price_vnd=0,
                active=False,
                assessment=True,
            ),
            headers=headers,
        )
        assert turned_off.status_code == 200
        off_revision = turned_off.json()["revision"]

        session = guest_client.post("/api/bookings/assessment-session", headers=headers)
        assert session.status_code == 204
        booked = guest_client.post(
            "/api/bookings/assessments",
            json={
                "store_id": hanoi,
                "starts_at": first_slot,
                "service_revision": off_revision,
                "contact": "0901234567",
            },
            headers={**headers, "Idempotency-Key": f"assess-{unique}"},
        )
        assert booked.status_code == 409
        assert booked.json()["detail"] == {"code": "service_unavailable"}
    finally:
        # Bật lại repair-assessment về trạng thái ban đầu
        with Session(database_engine()) as db, db.begin():
            row = db.get_one(Service, "repair-assessment", with_for_update=True)
            row.active = original["active"]
            row.revision = original["revision"]


def test_deactivated_assessment_owner_can_reschedule(
    service_workspace: tuple[str, str, int, date],
) -> None:
    unique, _, hanoi, day = service_workspace
    admin_client = TestClient(app, base_url=origin, client=(unique, 5000))
    guest_client = TestClient(app, base_url=origin, client=(f"{unique}-guest", 5001))
    other_client = TestClient(app, base_url=origin, client=(f"{unique}-other", 5002))
    headers = {"Origin": origin}
    sign_in(admin_client, unique, "admin")

    with Session(database_engine()) as db:
        db.add(WorkshopDay(store_id=hanoi, day=day, intervals=[[480, 570]]))
        db.commit()

    rows = admin_client.get("/api/admin/services").json()
    original = next(row for row in rows if row["code"] == "repair-assessment")
    avail = guest_client.get(
        f"/api/workshop/availability?store_id={hanoi}&day={day}&service=repair-assessment"
    )
    assert avail.status_code == 200
    first_slot, _, later_slot = avail.json()["starts_at"][:3]

    booking_id: UUID | None = None
    try:
        session = guest_client.post("/api/bookings/assessment-session", headers=headers)
        assert session.status_code == 204
        booked = guest_client.post(
            "/api/bookings/assessments",
            json={
                "store_id": hanoi,
                "starts_at": first_slot,
                "service_revision": original["revision"],
                "contact": "0901234567",
            },
            headers={**headers, "Idempotency-Key": f"move-{unique}"},
        )
        assert booked.status_code == 201, booked.text
        booking = booked.json()
        booking_id = UUID(booking["id"])

        turned_off = admin_client.put(
            "/api/admin/services/repair-assessment",
            json=valid_payload(
                original["revision"],
                name_vi=original["name_vi"],
                name_en=original["name_en"],
                minutes=original["minutes"],
                price_vnd=0,
                active=False,
                assessment=True,
            ),
            headers=headers,
        )
        assert turned_off.status_code == 200

        # Không có booking_id: bị chặn 404
        blocked = guest_client.get(
            f"/api/workshop/availability?store_id={hanoi}&day={day}&service=repair-assessment"
        )
        assert blocked.status_code == 404

        # Chủ lịch truyền đúng booking_id: vẫn lấy được slot trống và đổi giờ
        other_client.post("/api/bookings/assessment-session", headers=headers)
        other_blocked = other_client.get(
            f"/api/workshop/availability?store_id={hanoi}&day={day}&service=repair-assessment&booking_id={booking_id}"
        )
        assert other_blocked.status_code == 404

        owner_avail = guest_client.get(
            f"/api/workshop/availability?store_id={hanoi}&day={day}&service=repair-assessment&booking_id={booking_id}"
        )
        assert owner_avail.status_code == 200, owner_avail.text
        assert later_slot in owner_avail.json()["starts_at"]

        moved = guest_client.post(
            f"/api/bookings/{booking_id}/reschedule",
            json={"revision": booking["revision"], "starts_at": later_slot},
            headers=headers,
        )
        assert moved.status_code == 200, moved.text
        assert moved.json()["state"] == "booked"
        assert datetime.fromisoformat(
            moved.json()["starts_at"]
        ) == datetime.fromisoformat(later_slot)
    finally:
        with Session(database_engine()) as db, db.begin():
            if booking_id is not None:
                db.execute(
                    delete(Assessment).where(Assessment.booking_id == booking_id)
                )
                db.execute(delete(Booking).where(Booking.id == booking_id))
            row = db.get_one(Service, "repair-assessment", with_for_update=True)
            row.active = original["active"]
            row.revision = original["revision"]
