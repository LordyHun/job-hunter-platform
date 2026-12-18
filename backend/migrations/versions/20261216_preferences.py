"""users.profile becomes users.preferences, apart from the detailed profile in the cv tables"""

from alembic import op

revision = "2333666243a2"
down_revision = "730f659342cb"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("users", "profile", new_column_name="preferences")


def downgrade() -> None:
    op.alter_column("users", "preferences", new_column_name="profile")
