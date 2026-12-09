"""details kept about each company, and runs that read a company's website"""

import sqlalchemy as sa
from alembic import op

revision = "d8f3a5b2c417"
down_revision = "c6e2f8a1d935"
branch_labels = None
depends_on = None

COLUMNS = (
    ("website", sa.String()),
    ("summary", sa.String()),
    ("headquarters", sa.String()),
    ("size", sa.String()),
    ("rating", sa.Float()),
    ("review_count", sa.Integer()),
    ("rating_checked_on", sa.Date()),
    ("rating_note", sa.String()),
    ("logo", sa.LargeBinary()),
    ("website_read_at", sa.DateTime(timezone=True)),
)


def upgrade() -> None:
    for name, type in COLUMNS:
        op.add_column("companies", sa.Column(name, type, nullable=True))
    op.add_column("companies", sa.Column("notes", sa.String(), server_default="", nullable=False))
    op.add_column(
        "companies",
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.add_column("runs", sa.Column("company_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "runs_company_id_fkey", "runs", "companies", ["company_id"], ["id"], ondelete="SET NULL"
    )


def downgrade() -> None:
    op.drop_constraint("runs_company_id_fkey", "runs", type_="foreignkey")
    op.drop_column("runs", "company_id")
    for name in ("created_at", "notes", *(name for name, _ in reversed(COLUMNS))):
        op.drop_column("companies", name)
