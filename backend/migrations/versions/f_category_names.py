"""Give the categories of the catalogue names instead of their codes."""

import sqlalchemy as sa
from alembic import op

revision = "f_category_names"
down_revision = "f_review_samples"
branch_labels = None
depends_on = None

names = (
    ("adult", "Mũ bảo hiểm người lớn", "Adult helmets"),
    ("bag", "Túi yên xe", "Bike bags"),
    ("bar-tape", "Dây quấn ghi đông", "Bar tape"),
    ("bib-shorts", "Quần yếm đạp xe", "Bib shorts"),
    ("bottle", "Bình nước", "Water bottles"),
    ("bottle-cage", "Gọng bình nước", "Bottle cages"),
    ("bottle-cage-mount", "Ngàm gắn gọng bình nước", "Bottle cage mounts"),
    ("brake-pads", "Má phanh", "Brake pads"),
    ("cable", "Dây phanh và dây đề", "Brake and gear cables"),
    ("cadence-sensor", "Cảm biến guồng chân", "Cadence sensors"),
    ("chain", "Xích xe", "Chains"),
    ("child-seat", "Ghế chở trẻ em", "Child seats"),
    ("cleaner", "Dung dịch vệ sinh xe", "Bike cleaners"),
    ("fender", "Chắn bùn", "Mudguards"),
    ("floor-pump", "Bơm sàn", "Floor pumps"),
    ("front-light", "Đèn trước", "Front lights"),
    ("gloves", "Găng tay", "Gloves"),
    ("gps-computer", "Đồng hồ xe đạp GPS", "GPS computers"),
    ("indoor-trainer", "Bộ tập đạp xe trong nhà", "Indoor trainers"),
    ("inner-tube", "Săm xe", "Inner tubes"),
    ("jersey", "Áo đạp xe", "Jerseys"),
    ("kickstand", "Chân chống", "Kickstands"),
    ("light-set", "Bộ đèn trước và sau", "Light sets"),
    ("lock", "Khóa xe", "Locks"),
    ("lube", "Dầu bôi trơn xích", "Chain lube"),
    ("mini-pump", "Bơm mini", "Mini pumps"),
    ("multi-tool", "Bộ dụng cụ đa năng", "Multi-tools"),
    ("pannier", "Túi treo baga", "Panniers"),
    ("pedals", "Bàn đạp", "Pedals"),
    ("phone-mount", "Giá gắn điện thoại", "Phone mounts"),
    ("rear-light", "Đèn sau", "Rear lights"),
    ("rear-rack", "Baga sau", "Rear racks"),
    ("saddle", "Yên xe", "Saddles"),
    ("shoes", "Giày đạp xe", "Cycling shoes"),
    ("socks", "Tất đạp xe", "Cycling socks"),
    ("tyre", "Lốp xe", "Tyres"),
    ("tyre-lever", "Cây nạy lốp", "Tyre levers"),
    ("tyre-tool", "Dụng cụ lắp lốp", "Tyre fitting tools"),
)


def upgrade() -> None:
    # New rows too: the import of the catalogue keeps a row that is there.
    op.get_bind().execute(
        sa.text("""
            INSERT INTO product_categories AS old (code, name_vi, name_en)
            VALUES (:code, :vi, :en)
            ON CONFLICT (code) DO UPDATE SET
                name_vi = CASE WHEN old.name_vi = old.code
                    THEN excluded.name_vi ELSE old.name_vi END,
                name_en = CASE WHEN old.name_en = old.code
                    THEN excluded.name_en ELSE old.name_en END
        """),
        [{"code": code, "vi": vi, "en": en} for code, vi, en in names],
    )


def downgrade() -> None:
    # The names stay: the release before this one shows any name.
    pass
