"""postings sent to the AI, so that each is judged once"""

import sqlalchemy as sa
from alembic import op

revision = "f3a9c1d7e5b8"
down_revision = "d8f3a5b2c417"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sent_postings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("link_key", sa.String(), nullable=False),
        sa.Column("run_id", sa.Integer(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "link_key"),
    )


def downgrade() -> None:
    op.drop_table("sent_postings")
