"""postings you removed"""

import sqlalchemy as sa
from alembic import op

revision = "3b9d51f0c8a4"
down_revision = "e15d3a86c7b2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "jobs",
        sa.Column("removed_by_user", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("jobs", "removed_by_user")
