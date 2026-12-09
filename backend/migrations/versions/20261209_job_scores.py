"""a history of each job's profile fits, with the AI that gave each one

Each job's existing score becomes its first entry. Its AI is known when the job has a read run
that succeeded (the latest such run gave the score, unless a scout run returned the job again
since); jobs from the old tracker are marked as imported, and the rest as earlier, with no AI.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c6e2f8a1d935"
down_revision = "b4d1c9e7a206"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "job_scores",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.Integer(), nullable=False),
        sa.Column("scored_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("profile_fit", sa.Integer(), nullable=False),
        sa.Column("rationale", sa.String(), nullable=True),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("provider", sa.String(), nullable=True),
        sa.Column("model", sa.String(), nullable=True),
        sa.Column("prompt_name", sa.String(), nullable=True),
        sa.Column("run_id", sa.Integer(), nullable=True),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_job_scores_job_id"), "job_scores", ["job_id"], unique=False)
    op.execute(
        """
        INSERT INTO job_scores (job_id, scored_at, profile_fit, rationale, source, provider,
                                model, prompt_name, run_id, details)
        SELECT jobs.id,
               COALESCE(latest.finished_at, jobs.created_at),
               jobs.profile_fit,
               jobs.profile_fit_rationale,
               CASE WHEN latest.id IS NOT NULL THEN 'read'
                    WHEN jobs.source = 'Old tracker' THEN 'import'
                    ELSE 'earlier' END,
               latest.provider,
               latest.model,
               prompts.name,
               latest.id,
               jsonb_strip_nulls(jsonb_build_object(
                   'Matched skills', jobs.details -> 'Matched skills',
                   'Missing', jobs.details -> 'Missing',
                   'Seniority', jobs.details -> 'Seniority'))
        FROM jobs
        LEFT JOIN LATERAL (
            SELECT runs.* FROM runs
            WHERE runs.job_id = jobs.id AND runs.trigger = 'read' AND runs.status = 'succeeded'
            ORDER BY runs.finished_at DESC LIMIT 1
        ) latest ON true
        LEFT JOIN prompts ON prompts.id = latest.prompt_id
        WHERE jobs.profile_fit IS NOT NULL
        """
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_job_scores_job_id"), table_name="job_scores")
    op.drop_table("job_scores")
