from alembic import command
from alembic.config import Config


def test_migrations_match_the_models():
    """conftest has upgraded an empty database, so any difference means a missing migration."""
    command.check(Config("alembic.ini"))
