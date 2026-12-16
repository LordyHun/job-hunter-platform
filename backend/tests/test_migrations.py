from alembic import command
from alembic.config import Config
from sqlalchemy import text

from app.db import engine


def test_migrations_match_the_models():
    """conftest has upgraded an empty database, so any difference means a missing migration."""
    command.check(Config("alembic.ini"))


def test_renaming_the_profile_text_to_preferences_keeps_it(db):
    config = Config("alembic.ini")
    command.downgrade(config, "cd5d05fef7c7")
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO users (username, password_hash, timezone, profile) "
                    "VALUES ('kim', 'x', 'UTC', E'Remote only.\\nNo ad tech.')"
                )
            )
        command.upgrade(config, "head")
        with engine.connect() as connection:
            kept = connection.scalar(text("SELECT preferences FROM users"))
        assert kept == "Remote only.\nNo ad tech."
        command.downgrade(config, "cd5d05fef7c7")
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT profile FROM users")) == kept
    finally:
        command.upgrade(config, "head")
