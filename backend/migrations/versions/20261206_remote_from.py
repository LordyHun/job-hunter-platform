"""countries a prompt's remote roles must be open to"""

import sqlalchemy as sa
from alembic import op

revision = "5d2c8e7a41b9"
down_revision = "976904993ceb"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "prompts", sa.Column("remote_from", sa.String(), nullable=False, server_default="")
    )


def downgrade() -> None:
    op.drop_column("prompts", "remote_from")
