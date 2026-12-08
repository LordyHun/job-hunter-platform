"""read runs for one job, and the career board behind an embedded posting"""

import sqlalchemy as sa
from alembic import op

revision = "a7e3f19c0d52"
down_revision = "c00fd8a6babc"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("runs", sa.Column("job_id", sa.Integer(), nullable=True))
    op.add_column("runs", sa.Column("url", sa.String(), nullable=True))
    op.create_foreign_key(
        op.f("runs_job_id_fkey"), "runs", "jobs", ["job_id"], ["id"], ondelete="SET NULL"
    )
    op.add_column("jobs", sa.Column("board_url", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("jobs", "board_url")
    op.drop_constraint(op.f("runs_job_id_fkey"), "runs", type_="foreignkey")
    op.drop_column("runs", "url")
    op.drop_column("runs", "job_id")
