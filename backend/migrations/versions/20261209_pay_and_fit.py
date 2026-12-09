"""pay as an advertised range in euros per year, pay expectations, and profile fit

The pay text already saved is read into a range where it has figures, and kept as pay notes
unless it says nothing besides them, so none of it is lost. Ranges in other currencies get their
value in euros from the worker, which can reach the ECB. The fit score becomes the profile fit.
"""

import sqlalchemy as sa
from alembic import op

revision = "b4d1c9e7a206"
down_revision = "a7e3f19c0d52"
branch_labels = None
depends_on = None

PAY_COLUMNS: list[tuple[str, type[sa.types.TypeEngine]]] = [
    ("pay_minimum", sa.Integer),
    ("pay_maximum", sa.Integer),
    ("pay_currency", sa.String),
    ("pay_period", sa.String),
    ("pay_minimum_eur", sa.Integer),
    ("pay_maximum_eur", sa.Integer),
    ("pay_notes", sa.String),
]


def upgrade() -> None:
    for name, kind in PAY_COLUMNS:
        op.add_column("jobs", sa.Column(name, kind(), nullable=True))
    op.add_column("users", sa.Column("pay_minimum", sa.Integer(), nullable=True))
    op.add_column("users", sa.Column("pay_target", sa.Integer(), nullable=True))
    op.alter_column("jobs", "fit_score", new_column_name="profile_fit")
    op.alter_column("jobs", "fit_rationale", new_column_name="profile_fit_rationale")

    connection = op.get_bind()
    rows = connection.execute(
        sa.text("SELECT id, compensation FROM jobs WHERE compensation IS NOT NULL")
    ).all()
    if rows:  # imported here, so that an empty database never needs this module
        from app.pay import PER_YEAR, is_only_pay, parse_pay

        for job_id, text in rows:
            text = " ".join(text.split())
            pay = parse_pay(text)
            values: dict[str, object] = {
                "id": job_id,
                "notes": None if pay and is_only_pay(text) else text[:500] or None,
            }
            if pay:
                factor = PER_YEAR[pay.period] if pay.currency == "EUR" else None
                values |= {
                    "minimum": pay.minimum,
                    "maximum": pay.maximum,
                    "currency": pay.currency,
                    "period": pay.period,
                    "minimum_eur": round(pay.minimum * factor) if factor else None,
                    "maximum_eur": round(pay.maximum * factor) if factor else None,
                }
            else:
                values |= dict.fromkeys(
                    ["minimum", "maximum", "currency", "period", "minimum_eur", "maximum_eur"]
                )
            connection.execute(
                sa.text(
                    "UPDATE jobs SET pay_minimum = :minimum, pay_maximum = :maximum, "
                    "pay_currency = :currency, pay_period = :period, "
                    "pay_minimum_eur = :minimum_eur, pay_maximum_eur = :maximum_eur, "
                    "pay_notes = :notes WHERE id = :id"
                ),
                values,
            )
    op.drop_column("jobs", "compensation")


def downgrade() -> None:
    op.add_column("jobs", sa.Column("compensation", sa.String(), nullable=True))
    op.execute(
        "UPDATE jobs SET compensation = COALESCE(pay_notes, pay_currency || ' ' || "
        "CASE WHEN pay_minimum = pay_maximum THEN to_char(pay_minimum, 'FM999,999,999') "
        "ELSE to_char(pay_minimum, 'FM999,999,999') || ' - ' || "
        "to_char(pay_maximum, 'FM999,999,999') END || ' per ' || pay_period)"
    )
    op.alter_column("jobs", "profile_fit_rationale", new_column_name="fit_rationale")
    op.alter_column("jobs", "profile_fit", new_column_name="fit_score")
    op.drop_column("users", "pay_target")
    op.drop_column("users", "pay_minimum")
    for name, _ in reversed(PAY_COLUMNS):
        op.drop_column("jobs", name)
