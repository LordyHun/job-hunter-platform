"""plan usage"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "7c0e4b9a2f13"
down_revision = "1b5539d75c68"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("runs", sa.Column("usage_before", postgresql.JSONB()))
    op.add_column("runs", sa.Column("usage_after", postgresql.JSONB()))


def downgrade() -> None:
    op.drop_column("runs", "usage_after")
    op.drop_column("runs", "usage_before")
