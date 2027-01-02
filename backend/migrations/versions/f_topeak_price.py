"""Backfill the verified maker price for the previously unpriced CAGEMOUNT."""

import json

import sqlalchemy as sa
from alembic import op

revision = "f_topeak_price"
down_revision = "f_illuminator_photo"
branch_labels = None
depends_on = None

source = {
    "url": "https://www.topeak.com/us/en/product/332-CAGEMOUNT",
    "accessed_on": "2027-01-02",
}
price = {
    "vnd": 208290,
    "original_amount": 7.95,
    "original_currency": "USD",
    "converted": True,
    "rate_vnd_per_unit": 26200.0,
    "rate_date": "2027-01-02",
    "rate_source": {
        "url": "https://portal.vietcombank.com.vn/Usercontrols/TVPortal.TyGia/pXML.aspx",
        "accessed_on": "2027-01-02",
    },
    "rate_type": "Vietcombank sell",
    "source": source,
}


def upgrade() -> None:
    op.execute(
        sa.text("""
            WITH priced AS (
                UPDATE variants AS v SET price_vnd = :vnd
                FROM products AS p
                WHERE v.product_id = p.id AND p.slug = 'topeak-cagemount'
                  AND v.sku = 'TORI-TOPEAK-CAGEMOUNT-1' AND v.price_vnd IS NULL
                  AND p.provenance->'missing' ? 'price'
                RETURNING v.product_id
            )
            UPDATE products AS p SET provenance = jsonb_set(
                jsonb_set(
                    jsonb_set(p.provenance, '{price}', CAST(:price AS jsonb)),
                    '{sources,price}', CAST(:source AS jsonb)
                ),
                '{missing}', (p.provenance->'missing') - 'price'
            )
            FROM priced WHERE p.id = priced.product_id
        """).bindparams(
            vnd=price["vnd"], price=json.dumps(price), source=json.dumps(source)
        )
    )


def downgrade() -> None:
    # Keep the sourced price and any orders placed since the upgrade.
    pass
