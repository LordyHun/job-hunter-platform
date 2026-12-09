"""when each job last changed, and the run behind each timeline entry

Existing jobs get the time of their latest timeline entry or profile fit, or when they were found.
"""

import sqlalchemy as sa
from alembic import op

revision = "e2b7c4d9f160"
down_revision = "d8f3a5b2c417"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))
    # A timeline entry can be dated by hand, even in the future, so none counts after now.
    op.execute(
        """
        UPDATE jobs SET updated_at = LEAST(now(), GREATEST(
            created_at,
            (SELECT max(occurred_at) FROM job_events WHERE job_events.job_id = jobs.id),
            (SELECT max(scored_at) FROM job_scores WHERE job_scores.job_id = jobs.id)
        ))
        """
    )
    op.alter_column("jobs", "updated_at", nullable=False)
    op.add_column("job_events", sa.Column("run_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "job_events_run_id_fkey", "job_events", "runs", ["run_id"], ["id"], ondelete="SET NULL"
    )
    op.create_index(op.f("ix_job_events_run_id"), "job_events", ["run_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_job_events_run_id"), table_name="job_events")
    op.drop_constraint("job_events_run_id_fkey", "job_events", type_="foreignkey")
    op.drop_column("job_events", "run_id")
    op.drop_column("jobs", "updated_at")
