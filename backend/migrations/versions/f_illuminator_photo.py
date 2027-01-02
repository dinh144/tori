"""Add the verified product photo to shops seeded before it was available."""

from alembic import op

revision = "f_illuminator_photo"
down_revision = "f_money_event_dates"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        UPDATE products
        SET provenance = provenance || jsonb_build_object(
            'photos', jsonb_build_array(jsonb_build_object(
                'url', '/photos/giant-illuminator-light-combo/e0c908dfe31acd46.webp',
                'angle', NULL,
                'accessed_on', '2027-01-02',
                'source_url', 'https://giant.vn/wp-content/uploads/2019/06/570916_giant_light_illuminator_combo.jpg'
            )),
            'missing', COALESCE(provenance->'missing', '[]'::jsonb) - 'photos'
        ), revision = revision + 1
        WHERE slug = 'giant-illuminator-light-combo'
            AND COALESCE(provenance->'photos', '[]'::jsonb) = '[]'::jsonb
    """)


def downgrade() -> None:
    pass
