"""Vẽ sơ đồ ER trong 02-mo-hinh-du-lieu.md từ các model SQLAlchemy, hoặc kiểm tra nó còn khớp.

Chạy trong backend/ (không cần cơ sở dữ liệu):
    uv run --locked python ../docs/bao-cao/er.py            kiểm tra; thoát mã 1 nếu lệch
    uv run --locked python ../docs/bao-cao/er.py --write    viết lại các phần được sinh ra
"""

import inspect
import re
import sys
from difflib import unified_diff
from pathlib import Path

backend = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(backend))

from sqlalchemy import ForeignKeyConstraint, Table, UniqueConstraint

from tori.models import Base

document = Path(__file__).with_name("02-mo-hinh-du-lieu.md")

# Mỗi bảng nằm ở đúng một nhóm. Thêm bảng mới vào models.py thì phải thêm vào đây.
areas = {
    "tai-khoan": {
        "stores": "Cửa hàng",
        "users": "Tài khoản: khách, nhân viên, quản trị",
        "identities": "Danh tính Google, Facebook gắn với tài khoản",
        "sessions": "Phiên đăng nhập, chỉ lưu hàm băm của mã",
        "guest_sessions": "Phiên của khách chưa đăng nhập",
        "login_limits": "Bộ đếm giới hạn số lần gọi theo khóa và khung giờ",
        "mail_proofs": "Bằng chứng gửi qua thư (xác minh, đặt lại mật khẩu, mở đơn...)",
        "mail_proof_tokens": "Hàm băm của mã trong từng thư",
        "social_signup_proofs": "Đăng ký qua mạng xã hội còn chờ xác nhận email",
        "order_access_grants": "Quyền mở một đơn của khách vãng lai qua thư",
        "order_claims": "Đơn của khách vãng lai đã được nhận về một tài khoản",
        "account_deletions": "Yêu cầu xóa tài khoản và kết quả",
        "desk_role_changes": "Lịch sử đổi vai trò, kèm lý do",
        "admin_audit_events": "Nhật ký thao tác quản trị",
    },
    "danh-muc": {
        "product_categories": "Loại sản phẩm",
        "products": "Sản phẩm: xe, phụ kiện, phụ tùng...",
        "bikes": "Phần riêng của sản phẩm là xe",
        "product_translations": "Tên và mô tả theo ngôn ngữ",
        "product_finishes": "Màu của sản phẩm",
        "variants": "Biến thể bán được (SKU), giá và khối lượng",
        "size_rules": "Bảng cỡ theo hãng, có nguồn",
        "product_media": "Ảnh đại diện và mô hình 3D",
        "product_photos": "Ảnh do quản trị viên tải lên",
        "part_hotspots": "Điểm gắn phụ tùng trên ảnh hoặc mô hình",
        "hardware_fit_evidence": "Bằng chứng hai biến thể lắp vừa nhau",
        "journal_posts": "Bài nhật ký song ngữ",
        "launch_items": "Món cửa hàng cân nhắc nhập, để khách bỏ phiếu",
        "launch_votes": "Phiếu của khách, mỗi người một phiếu cho mỗi món",
    },
    "kho": {
        "inventory": "Tồn kho theo cửa hàng, biến thể và lô",
        "holds": "Giữ hàng của một đơn tại một cửa hàng",
        "hold_lines": "Số lượng giữ theo biến thể và lô",
        "stock_movements": "Sổ kho do đơn hàng gây ra",
        "desk_stock_movements": "Sổ kho do nhân viên nhập hoặc điều chỉnh",
        "stock_pair_revisions": "Số phiên bản để báo tồn kho công khai thay đổi",
    },
    "gio-hang": {
        "checkouts": "Một lần mua của khách hoặc khách vãng lai",
        "carts": "Giỏ hàng của lần mua",
        "cart_lines": "Dòng hàng trong giỏ",
        "cart_services": "Dịch vụ xưởng trong giỏ",
        "cart_proposals": "Đề nghị thêm hàng của trợ lý, chờ khách xác nhận",
        "quotes": "Báo giá đóng băng, có hạn",
        "exchange_rates": "Tỷ giá USD theo ngày",
        "setups": "Cấu hình xe khách đã lưu",
        "setup_items": "Món trong cấu hình đã lưu",
        "discount_policy": "Trần giảm giá chung (một dòng)",
        "discount_codes": "Mã giảm giá",
        "reward_rules": "Các phiên bản luật điểm thưởng",
        "reward_accounts": "Ví điểm",
        "reward_entries": "Sổ điểm chỉ ghi thêm",
    },
    "don-hang": {
        "orders": "Đơn hàng và ảnh chụp điều khoản lúc đặt",
        "order_lines": "Dòng hàng của đơn",
        "order_units": "Từng chiếc hàng, có giá thực trả riêng",
        "order_history": "Lịch sử thao tác trên đơn",
        "order_actions": "Kết quả đã trả cho một khóa chống lặp",
        "shipments": "Kiện giao từ một cửa hàng",
        "transfers": "Chuyển hàng giữa hai cửa hàng để nhận",
        "delivery_trips": "Chuyến giao mô phỏng của một kiện, mỗi lần giao một dòng",
        "pickup_slots": "Khung giờ nhận hàng",
        "appointments": "Lịch nhận hàng của đơn",
        "delivery_localities": "Khu vực giao hàng",
        "delivery_coverage": "Cửa hàng nào giao khu vực nào, mấy ngày",
        "shipping_weight_bands": "Phí giao theo khối lượng",
    },
    "thanh-toan": {
        "payments": "Thanh toán của đơn",
        "capture_decisions": "Quyết định khi có tiền: giữ đơn hay trả lại",
        "refunds": "Khoản hoàn tiền",
        "refund_units": "Chiếc hàng nào thuộc khoản hoàn nào",
        "refund_attempts": "Từng lần gửi lệnh hoàn tới Stripe",
        "event_inbox": "Sự kiện Stripe đã nhận, chờ xử lý",
        "outbox_jobs": "Việc gửi ra ngoài: phiên Stripe, thư",
    },
    "sau-ban": {
        "return_claims": "Yêu cầu trả hoặc đổi một chiếc hàng",
        "return_photos": "Ảnh của yêu cầu trả hàng và thu xe cũ",
        "trade_ins": "Yêu cầu thu xe cũ và số tiền trừ",
        "warranty_requests": "Yêu cầu bảo hành",
        "frame_serials": "Số khung đã ghi khi giao xe",
        "handover_events": "Nhật ký lắp và giao xe",
        "reviews": "Đánh giá của người đã nhận hàng, và đánh giá mẫu có dấu riêng",
        "review_changes": "Lịch sử ẩn, hiện đánh giá",
    },
    "xuong": {
        "services": "Dịch vụ của xưởng",
        "workshop_days": "Giờ mở cửa của xưởng theo ngày",
        "bookings": "Lịch hẹn xưởng",
        "booking_units": "Chiếc hàng cần lắp trong lịch hẹn",
        "assessments": "Lịch miễn phí: kiểm tra, chạy thử, bảo dưỡng năm đầu",
        "repair_quotes": "Các phiên bản báo giá sửa chữa",
        "repair_lines": "Dòng công việc trong báo giá",
        "repair_stock_movements": "Sổ kho do sửa chữa gây ra",
        "fit_notices": "Thông báo thu hồi xác nhận lắp vừa",
    },
    "ho-tro": {
        "support_threads": "Cuộc trò chuyện với nhân viên",
        "support_messages": "Tin nhắn",
        "support_hours": "Giờ hỗ trợ (một dòng)",
        "assistant_settings": "Công tắc và trần chi của trợ lý (một dòng)",
        "assistant_daily_spend": "Chi phí trợ lý theo ngày",
        "assistant_daily_turns": "Số lượt hỏi theo người và ngày",
        "assistant_turns": "Kết quả từng lượt hỏi, không có nội dung",
        "assistant_exchanges": "Các lượt gần nhất của một phiên, để hỏi tiếp",
        "assistant_address_keys": "Khóa của ngày để băm địa chỉ mạng",
        "knowledge_answers": "Câu trả lời nhân viên viết sẵn, hai ngôn ngữ",
        "knowledge_texts": "Các đoạn chữ để tìm câu trả lời gần đúng",
    },
}


def type_name(column) -> str:
    name = column.type.compile(dialect=dialect).lower()
    return {
        "timestamp with time zone": "timestamptz",
        "integer": "int",
        "double precision": "float8",
    }.get(name, name)


def unique(table: Table, columns: list[str]) -> bool:
    """Khóa ngoại có là duy nhất không: khi đó bảng con có nhiều nhất một dòng."""
    keys = [{c.name for c in table.primary_key}]
    keys += [
        {c.name for c in item.columns}
        for item in table.constraints
        if isinstance(item, UniqueConstraint)
    ]
    # Chỉ mục duy nhất trên biểu thức hoặc có điều kiện: xem điều kiện "cột đó có giá trị".
    for index in table.indexes:
        where = index.dialect_options["postgresql"]["where"]
        if index.unique and (
            where is None or str(where) == f"{columns[0]} IS NOT NULL"
        ):
            keys.append({getattr(item, "name", None) for item in index.expressions})
    return any(key <= set(columns) for key in keys)


def columns(name: str) -> str:
    """Các cột của một bảng, viết thành chữ: để trong hình thì hình quá rộng, không đọc được."""
    table = Base.metadata.tables[name]
    words = []
    for column in table.columns:
        alone = unique(table, [column.name]) and not column.primary_key
        keys = [
            key
            for key, holds in (
                ("PK", column.primary_key),
                ("FK", column.foreign_keys),
                ("UK", alone),
                ("có thể trống", column.nullable),
            )
            if holds
        ]
        words.append(
            f"`{column.name}` {type_name(column)}"
            + (f" ({', '.join(keys)})" if keys else "")
        )
    return f"- **{name}**: {'; '.join(words)}"


def diagram(tables: dict[str, str]) -> tuple[str, list[str]]:
    """Hình, và các bảng không vẽ vì không nối với bảng nào."""
    # Nhiều khóa ngoại tới cùng một bảng thì vẽ chung một đường, để nhãn không đè nhau.
    lines: dict[tuple[str, str], tuple[bool, bool, list[str]]] = {}
    for name in tables:
        table = Base.metadata.tables[name]
        links = [c for c in table.constraints if isinstance(c, ForeignKeyConstraint)]
        for link in sorted(links, key=lambda item: item.column_keys):
            optional = any(table.c[key].nullable for key in link.column_keys)
            pair = (link.referred_table.name, name)
            was, one, labels = lines.get(pair, (False, True, []))
            lines[pair] = (
                was or optional,
                one and unique(table, link.column_keys),
                [*labels, ", ".join(link.column_keys)],
            )
    # Nhóm xưởng nối thành chuỗi dài, vẽ ngang thì chữ quá nhỏ.
    way = "TB" if tables is areas["xuong"] else "LR"
    drawn = [
        f"    {parent} {'|o' if optional else '||'}--{'o|' if one else 'o{'}"
        f' {child} : "{" / ".join(labels)}"'
        for (parent, child), (optional, one, labels) in lines.items()
    ]
    linked = {name for pair in lines for name in pair}
    return "\n".join(["erDiagram", f"    direction {way}", *drawn]), [
        name for name in tables if name not in linked
    ]


def section(tables: dict[str, str]) -> str:
    rows = ["| Bảng | Nội dung | Số cột | Nơi khai báo |", "| --- | --- | --- | --- |"]
    for name, purpose in tables.items():
        line = inspect.getsourcelines(classes[name])[1]
        count = len(Base.metadata.tables[name].columns)
        rows.append(
            f"| `{name}` | {purpose} | {count} | `backend/tori/models.py:{line}` |"
        )
    picture, alone = diagram(tables)
    note = f"Không vẽ vì không nối với bảng nào: {', '.join(f'`{n}`' for n in alone)}."
    details = ["<details><summary>Các cột</summary>", "", *map(columns, tables)]
    return "\n".join(
        [*rows, "", "```mermaid", picture, "```", ""]
        + ([note, ""] if alone else [])
        + [*details, "", "</details>"]
    )


def main() -> int:
    placed = [name for tables in areas.values() for name in tables]
    known = set(Base.metadata.tables)
    if len(placed) != len(set(placed)) or set(placed) != known:
        repeated = {name for name in placed if placed.count(name) > 1}
        print("Chưa xếp nhóm:", sorted(known - set(placed)))
        print("Không còn trong models.py:", sorted(set(placed) - known))
        print("Xếp hai lần:", sorted(repeated))
        return 1
    old = document.read_text(encoding="utf-8")
    marked = re.findall(r"<!-- er:([\w-]+) -->\n.*?<!-- /er -->", old, flags=re.DOTALL)
    if sorted(marked) != sorted(areas):
        print("Các dấu <!-- er:... --> không khớp với các nhóm:", marked)
        return 1
    new = re.sub(
        r"(<!-- er:([\w-]+) -->\n).*?(<!-- /er -->)",
        lambda found: f"{found[1]}{section(areas[found[2]])}\n{found[3]}",
        old,
        flags=re.DOTALL,
    )
    if "--write" in sys.argv[1:]:
        document.write_text(new, encoding="utf-8")
    elif new != old:
        print(
            *unified_diff(
                old.splitlines(), new.splitlines(), "tài liệu", "models.py", lineterm=""
            ),
            sep="\n",
        )
        return 1
    print(f"Khớp: {len(known)} bảng, {len(areas)} sơ đồ.")
    return 0


classes = {mapper.local_table.name: mapper.class_ for mapper in Base.registry.mappers}

if __name__ == "__main__":
    from sqlalchemy.dialects import postgresql

    dialect = postgresql.dialect()
    raise SystemExit(main())
