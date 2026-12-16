# ruff: noqa: RUF001, RUF003, F811 (dashes as postings write them; the scout fixtures)
from types import SimpleNamespace

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select, text

from app import pay
from app.db import engine
from app.jobs import new_job
from app.models import Job, Notification, User
from app.pay import Pay, euros_per_year, parse_pay, pay_fit, set_pay, set_pay_text
from app.scout import prompt_builder
from tests.conftest import RATES
from tests.test_scout import found, page_checks, scout  # noqa: F401

REAL_FETCH = pay.fetch_rates  # before the conftest replaces it in each test


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("EUR 50,000 - 60,000 (annual)", Pay(50_000, 60_000, "EUR", "year")),
        ("USD 120,000", Pay(120_000, 120_000, "USD", "year")),
        ("€60k–75k a year", Pay(60_000, 75_000, "EUR", "year")),
        ("$100k - $120k", Pay(100_000, 120_000, "USD", "year")),
        ("€70K – €90K • Offers Equity", Pay(70_000, 90_000, "EUR", "year")),
        ("60.000 - 75.000 € brutto", Pay(60_000, 75_000, "EUR", "year")),
        ("60k-75k EUR", Pay(60_000, 75_000, "EUR", "year")),
        ("£45,000.50 per annum", Pay(45_000, 45_000, "GBP", "year")),
        ("CHF 500 - 650 (day)", Pay(500, 650, "CHF", "day")),
        ("USD 40 - 60 (hourly)", Pay(40, 60, "USD", "hour")),
        ("$85/hr", Pay(85, 85, "USD", "hour")),
        ("PLN 20 000 - 28 000 (monthly)", Pay(20_000, 28_000, "PLN", "month")),
        ("EUR 4,500", Pay(4_500, 4_500, "EUR", "month")),  # too small for a year
        ("1 - 2 years of Python, $90k", Pay(90_000, 90_000, "USD", "year")),
        # One range per place: the one in euros wins.
        ("USD 150,000 - 180,000; EUR 100,000 - 120,000", Pay(100_000, 120_000, "EUR", "year")),
        ("Competitive", None),
        ("10% bonus", None),
        ("2026 salary review", None),
        ("", None),
    ],
)
def test_reads_pay_from_text(text, expected):
    assert parse_pay(text) == expected


def test_text_with_remarks_is_kept_as_pay_notes():
    job = Job()
    set_pay_text(job, "EUR 50,000 - 60,000 (annual)")
    assert (job.pay_minimum, job.pay_maximum, job.pay_notes) == (50_000, 60_000, None)
    job = Job()
    set_pay_text(job, "€70K – €90K • Offers Equity")
    assert (job.pay_minimum, job.pay_notes) == (70_000, "€70K – €90K • Offers Equity")
    job = Job()
    set_pay_text(job, "Competitive")
    assert (job.pay_minimum, job.pay_notes) == (None, "Competitive")


def test_converts_to_euros_per_year():
    assert euros_per_year(Pay(125_000, 150_000, "USD", "year")) == (100_000, 120_000)
    assert euros_per_year(Pay(500, 600, "CHF", "day")) == (110_000, 132_000)  # 220 days
    assert euros_per_year(Pay(4_000, 5_000, "EUR", "month")) == (48_000, 60_000)
    assert euros_per_year(Pay(50, 50, "GBP", "hour")) == (110_000, 110_000)  # 8 × 220 hours
    assert euros_per_year(Pay(1, 1, "XYZ", "year")) is None


def test_rates_are_kept_when_the_ecb_cannot_be_reached(monkeypatch):
    calls = []

    def fetch():
        calls.append(1)
        if len(calls) > 1:
            raise httpx.ConnectError("down")
        return dict(RATES)

    monkeypatch.setattr(pay, "fetch_rates", fetch)
    clock = SimpleNamespace(now=1000.0)
    monkeypatch.setattr(pay.time, "monotonic", lambda: clock.now)
    assert pay.rates()["USD"] == 1.25
    assert pay.rates()["USD"] == 1.25
    assert len(calls) == 1  # read at most twice a day
    clock.now += pay.RATES_SECONDS
    assert pay.rates()["USD"] == 1.25  # the last ones read
    clock.now += 60
    pay.rates()
    assert len(calls) == 2  # not tried again straight away


def test_reads_the_ecb_answer(monkeypatch):
    answer = b"""<?xml version="1.0" encoding="UTF-8"?>
<gesmes:Envelope xmlns:gesmes="http://www.gesmes.org/xml/2002-08-01"
    xmlns="http://www.ecb.int/vocabulary/2002-08-01/eurofxref">
  <gesmes:subject>Reference rates</gesmes:subject>
  <Cube><Cube time="2026-12-08">
    <Cube currency="USD" rate="1.1650"/><Cube currency="GBP" rate="0.8712"/>
  </Cube></Cube>
</gesmes:Envelope>"""
    request = httpx.Request("GET", pay.RATES_URL)
    monkeypatch.setattr(pay, "fetch_rates", REAL_FETCH)
    monkeypatch.setattr(
        pay.httpx, "get", lambda url, **_: httpx.Response(200, content=answer, request=request)
    )
    assert pay.fetch_rates() == {"USD": 1.165, "GBP": 0.8712}


def test_pay_in_another_currency_is_converted_once_the_rate_is_known(db, user, monkeypatch):
    def down():
        raise httpx.ConnectError("down")

    monkeypatch.setattr(pay, "fetch_rates", down)
    job = new_job(user.id, "Acme", "Engineer", None, source="test", details={})
    set_pay(job, Pay(125_000, 125_000, "USD", "year"))
    db.add(job)
    db.commit()
    assert (job.pay_minimum, job.pay_minimum_eur) == (125_000, None)
    assert pay.convert_missing(db, user.id) == 0
    monkeypatch.setattr(pay, "fetch_rates", lambda: dict(RATES))
    monkeypatch.setattr(pay, "_rates", pay._Rates({}))
    assert pay.convert_missing(db, user.id) == 1
    assert (job.pay_minimum_eur, job.pay_maximum_eur) == (100_000, 100_000)


def job_paying(low: int | None, high: int | None) -> Job:
    return Job(pay_minimum_eur=low, pay_maximum_eur=high)


def test_pay_fit_is_judged_by_the_midpoint():
    assert pay_fit(job_paying(70_000, 90_000), 60_000, 80_000) == 100  # midpoint 80,000
    assert pay_fit(job_paying(60_000, 80_000), 60_000, 80_000) == 50
    assert pay_fit(job_paying(40_000, 70_000), 60_000, 80_000) == 0  # midpoint 55,000
    assert pay_fit(job_paying(None, None), 60_000, 80_000) is None  # no published pay
    assert pay_fit(job_paying(70_000, 90_000), None, None) is None  # no expectations
    assert pay_fit(job_paying(70_000, 90_000), None, 85_000) == 0
    assert pay_fit(job_paying(70_000, 90_000), 75_000, None) == 100


def test_pay_expectations_are_saved_and_give_each_job_a_pay_fit(db, user, client):
    job = new_job(user.id, "Acme", "Engineer", None, source="test", details={})
    set_pay(job, Pay(75_000, 100_000, "USD", "year"))  # 60,000 to 80,000 EUR
    db.add(job)
    db.commit()
    [listed] = client.get("/api/jobs").json()
    assert (listed["pay_fit"], listed["pay_minimum_eur"]) == (None, 60_000)

    body = {
        "timezone": "Europe/Athens",
        "preferences": "Remote only",
        "pay_minimum": "60000",
        "pay_target": "",
    }
    account = client.put("/api/account", json=body).json()
    assert (account["pay_minimum"], account["pay_target"]) == (60_000, None)
    assert account["preferences"] == "Remote only"
    body |= {"pay_target": "80000"}
    client.put("/api/account", json=body)
    [listed] = client.get("/api/jobs").json()
    assert listed["pay_fit"] == 50
    assert client.get(f"/api/jobs/{job.id}").json()["pay_fit"] == 50
    body |= {"pay_target": "50000"}
    assert client.put("/api/account", json=body).status_code == 422


def test_scout_saves_pay_and_profile_fit_but_never_sends_expectations(db, user, scout, monkeypatch):
    user.pay_minimum, user.pay_target = 61_234, 99_876
    db.commit()
    prompts = []
    real = prompt_builder.build_prompt

    def keep(db, run):
        brief = real(db, run)
        prompts.append(brief.text)
        return brief

    monkeypatch.setattr("app.scout.worker.build_prompt", keep)
    paid = {"low": 100_000, "high": 125_000, "currency": "usd", "period": "year"}
    run = scout(found(pay=paid | {"notes": "Plus equity"}, profile_fit=88))
    assert run.status == "succeeded", run.error
    job = db.scalars(select(Job)).one()
    assert (job.pay_minimum, job.pay_maximum, job.pay_currency) == (100_000, 125_000, "USD")
    assert (job.pay_minimum_eur, job.pay_maximum_eur) == (80_000, 100_000)
    assert (job.pay_notes, job.profile_fit) == ("Plus equity", 88)
    assert not any("61234" in p or "61,234" in p or "99876" in p for p in prompts)
    [note] = db.scalars(select(Notification)).all()
    assert "profile fit 88, pay fit 74" in note.body  # midpoint 90,000


def test_scout_never_replaces_known_pay_with_unknown(db, user, scout):
    scout(
        found(
            pay={"low": 70_000, "high": 80_000, "currency": "EUR", "period": "year", "notes": None}
        )
    )
    scout(found())
    job = db.scalars(select(Job)).one()
    assert (job.pay_minimum, job.pay_maximum) == (70_000, 80_000)


def test_incomplete_figures_from_the_ai_go_to_pay_notes(db, user, scout):
    scout(
        found(pay={"low": 90_000, "high": None, "currency": None, "period": "year", "notes": None})
    )
    job = db.scalars(select(Job)).one()
    assert (job.pay_minimum, job.pay_notes) == (None, "90,000 per year")


PREVIOUS = "a7e3f19c0d52"


def test_migration_reads_saved_pay_text_and_keeps_all_of_it(db):
    config = Config("alembic.ini")
    command.downgrade(config, PREVIOUS)
    try:
        with engine.begin() as connection:
            user_id = connection.scalar(
                text(
                    "INSERT INTO users (username, password_hash, timezone, profile) "
                    "VALUES ('kim', 'x', 'UTC', '') RETURNING id"
                )
            )
            for company, compensation, fit in [
                ("Acme", "EUR 50,000 - 60,000 (annual)", 80),
                ("Globex", "$100k - $120k + equity", 70),
                ("Initech", "Competitive", None),
                ("Umbrella", None, None),
            ]:
                connection.execute(
                    text(
                        "INSERT INTO jobs (user_id, company, company_key, title, title_key, "
                        "source, compensation, fit_score, fit_rationale, posting_status, "
                        "failed_checks, removed_by_user, details, application_status, notes, "
                        "created_at) VALUES (:user_id, :company, :company, 'Engineer', "
                        "'engineer', 'test', :compensation, :fit, 'Why', 'open', 0, false, "
                        "'{}', 'new', '', now())"
                    ),
                    {
                        "user_id": user_id,
                        "company": company,
                        "compensation": compensation,
                        "fit": fit,
                    },
                )
        command.upgrade(config, "head")
        rows = {job.company: job for job in db.scalars(select(Job))}
        acme, globex, initech = rows["Acme"], rows["Globex"], rows["Initech"]
        assert (acme.pay_minimum, acme.pay_maximum, acme.pay_currency) == (50_000, 60_000, "EUR")
        assert (acme.pay_minimum_eur, acme.pay_notes, acme.profile_fit) == (50_000, None, 80)
        assert (globex.pay_minimum, globex.pay_currency) == (100_000, "USD")
        assert (globex.pay_minimum_eur, globex.pay_notes) == (None, "$100k - $120k + equity")
        assert (initech.pay_minimum, initech.pay_notes) == (None, "Competitive")
        assert rows["Umbrella"].pay_notes is None
        assert acme.profile_fit_rationale == "Why"
        db.rollback()

        command.downgrade(config, PREVIOUS)
        with engine.connect() as connection:
            back: dict[str, str | None] = dict(
                connection.execute(text("SELECT company, compensation FROM jobs")).all()
            )
        assert back == {
            "Acme": "EUR 50,000 - 60,000 per year",
            "Globex": "$100k - $120k + equity",
            "Initech": "Competitive",
            "Umbrella": None,
        }
    finally:
        command.upgrade(config, "head")
    assert db.scalar(select(User).where(User.username == "kim"))
