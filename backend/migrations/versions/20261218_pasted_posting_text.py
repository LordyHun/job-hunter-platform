"""when the user pasted a job's posting text, which readings and scout runs then leave alone"""

import sqlalchemy as sa
from alembic import op

revision = "730f659342cb"
down_revision = "cd5d05fef7c7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("posting_pasted_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("jobs", "posting_pasted_at")
