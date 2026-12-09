import os

import psycopg
import pytest
from sqlalchemy.engine import make_url

# Tests get their own empty database next to the real one, and never touch the real one.
real = make_url(os.environ["DATABASE_URL"])
test_url = real.set(database="jobhunter_test")
with psycopg.connect(
    real.set(drivername="postgresql").render_as_string(hide_password=False), autocommit=True
) as connection:
    connection.execute("DROP DATABASE IF EXISTS jobhunter_test WITH (FORCE)")
    connection.execute("CREATE DATABASE jobhunter_test")
os.environ["DATABASE_URL"] = test_url.render_as_string(hide_password=False)

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.auth import password_hash  # noqa: E402
from app.db import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base, Prompt, Schedule, User  # noqa: E402

command.upgrade(Config("alembic.ini"), "head")
PASSWORD_HASH = password_hash.hash("correct horse")


@pytest.fixture
def db():
    with engine.begin() as connection:
        for table in reversed(Base.metadata.sorted_tables):
            connection.execute(table.delete())
    with SessionLocal() as session:
        yield session


def make_user(db, name: str) -> User:
    user = User(username=name, password_hash=PASSWORD_HASH, timezone="Europe/Athens")
    db.add(user)
    db.commit()
    return user


@pytest.fixture
def user(db) -> User:
    return make_user(db, "sam")


@pytest.fixture
def schedule(db, user) -> Schedule:
    prompt = Prompt(user_id=user.id, name="Scout", body="Find Python roles", feed_keywords="")
    schedule = Schedule(user_id=user.id, prompt=prompt, provider="claude", cron="17 8 * * *")
    db.add(schedule)
    db.commit()
    return schedule


def log_in(name: str) -> TestClient:
    client = TestClient(app, base_url="https://testserver")
    response = client.post("/api/login", json={"username": name, "password": "correct horse"})
    assert response.status_code == 200
    return client


@pytest.fixture
def client(user) -> TestClient:
    return log_in(user.username)


# Made-up rates, so that tests never reach the ECB: units of each currency for one euro.
RATES = {"USD": 1.25, "GBP": 0.8, "CHF": 1.0}


@pytest.fixture(autouse=True)
def exchange_rates(monkeypatch):
    from app import pay

    monkeypatch.setattr(pay, "_rates", pay._Rates({}))
    monkeypatch.setattr(pay, "fetch_rates", lambda: dict(RATES))
