"""what each watched board listed at every scout run, and where each sent posting was found"""

import sqlalchemy as sa
from alembic import op

revision = "cd5d05fef7c7"
down_revision = "f3a9c1d7e5b8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sent_postings", sa.Column("source", sa.String(), nullable=True))
    op.add_column("sent_postings", sa.Column("company_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        None, "sent_postings", "companies", ["company_id"], ["id"], ondelete="SET NULL"
    )
    op.create_index("ix_sent_postings_company_id", "sent_postings", ["company_id"])
    # A board posting's link key is "<kind>/<slug>/<posting id>". Feeds' sources stay unknown.
    op.execute(
        """
        UPDATE sent_postings s
        SET company_id = c.id, source = c.name || ' careers'
        FROM companies c
        WHERE c.user_id = s.user_id
          AND c.board_kind IS NOT NULL
          AND s.link_key = lower(c.board_kind || '/' || c.board_slug) || '/'
            || split_part(s.link_key, '/', 3)
          AND split_part(s.link_key, '/', 3) <> ''
          AND split_part(s.link_key, '/', 4) = ''
        """
    )
    op.create_table(
        "board_reads",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("run_id", sa.Integer(), nullable=True),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("board_kind", sa.String(), nullable=False),
        sa.Column("board_slug", sa.String(), nullable=False),
        sa.Column("roles", sa.Integer(), nullable=True),
        sa.Column("for_you", sa.Integer(), nullable=True),
        sa.Column("error", sa.String(), nullable=True),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_board_reads_company_id_read_at", "board_reads", ["company_id", "read_at"])


def downgrade() -> None:
    op.drop_index("ix_board_reads_company_id_read_at", table_name="board_reads")
    op.drop_table("board_reads")
    op.drop_index("ix_sent_postings_company_id", table_name="sent_postings")
    op.drop_column("sent_postings", "company_id")
    op.drop_column("sent_postings", "source")
