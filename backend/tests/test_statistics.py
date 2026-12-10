import json

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select, text

from app.db import engine
from app.models import BoardRead, Company, Run, SentPosting, now
from app.scout import prompt_builder, worker
from app.scout.runners import Answer
from app.scout.schedule import new_run
from app.sources import Posting, posting_check
from tests.conftest import log_in, make_user

BEFORE = "f3a9c1d7e5b8"  # the migration before board statistics
ACME_ROLE = "https://jobs.ashbyhq.com/acme/0b6a3a3e-1c1d-4f5e-9a8b-7c6d5e4f3a2b"


def answer(*jobs: dict) -> str:
    return json.dumps({"summary": "Done", "jobs": list(jobs), "rechecks": []})


def found(**changes) -> dict:
    return {
        "company": "Acme",
        "title": "Python Engineer",
        "url": ACME_ROLE,
        "listed_posting": None,
        "remote_rules": "EU",
        "pay": {"low": None, "high": None, "currency": None, "period": None, "notes": None},
        "contract_type": None,
        "posted_on": "2026-05-01",
        "evidence": "Read the posting",
        "matched_skills": ["Python"],
        "missing_requirements": [],
        "seniority_fit": "matches",
        "profile_fit_rationale": "Python",
        "profile_fit": 88,
    } | changes


@pytest.fixture
def scout(db, schedule, monkeypatch):
    """Runs the schedule once with a fake AI that gives this answer, and never goes online."""
    monkeypatch.setattr(posting_check, "check_posting", lambda url, boards: "unclear")

    def run(*jobs: dict) -> Run:
        monkeypatch.setitem(worker.RUNNERS, "claude", lambda prompt, model: Answer(answer(*jobs)))
        row = new_run(schedule, "manual")
        db.add(row)
        db.commit()
        worker.execute(db, row)
        assert row.status == "succeeded", row.error
        return row

    return run


@pytest.fixture
def boards(db, user, schedule, monkeypatch) -> dict[str, Company]:
    """Acme's board lists three roles, one of them for you, Globex's can't be read, Initech's
    is empty, and Hooli is excluded. A feed lists one more role."""

    def posting(source: str, company: str, title: str, url: str, where: str, board_id: str):
        return Posting(
            source=source,
            company=company,
            title=title,
            url=url,
            location=where,
            board_id=board_id,
            published_at=now(),
        )

    listed = {
        "acme": [
            posting("Acme careers", "Acme", "Python Engineer", ACME_ROLE, "Remote (EU)", "1"),
            posting("Acme careers", "Acme", "Sales Lead", f"{ACME_ROLE[:-1]}c", "Remote", "2"),
            posting("Acme careers", "Acme", "Python Dev", f"{ACME_ROLE[:-1]}d", "Remote (US)", "3"),
        ],
        "initech": [],
        "hooli": [
            posting("Hooli careers", "Hooli", "Python Engineer", "https://hooli.test/1", "", "1")
        ],
    }
    feed = [
        posting("Feed", "Umbrella", "Python Developer", "https://feed.test/jobs/1", "Remote", "")
    ]

    def read_board(kind: str, slug: str, name: str) -> list[Posting]:
        if slug == "globex":
            request = httpx.Request("GET", "https://boards-api.greenhouse.io/v1/boards/globex")
            response = httpx.Response(404, request=request)
            raise httpx.HTTPStatusError("Not found", request=request, response=response)
        return listed[slug]

    monkeypatch.setattr(prompt_builder, "read_board", read_board)
    monkeypatch.setattr(prompt_builder, "read_feeds", lambda keywords: feed)
    companies = {
        slug: Company(
            user_id=user.id,
            name=slug.capitalize(),
            name_key=slug,
            board_kind=kind,
            board_slug=slug,
            excluded=slug == "hooli",
        )
        for slug, kind in [
            ("acme", "ashby"),
            ("globex", "greenhouse"),
            ("initech", "lever"),
            ("hooli", "ashby"),
        ]
    }
    db.add_all(companies.values())
    schedule.prompt.feed_keywords = "python"
    schedule.prompt.remote_from = "Portugal"
    db.commit()
    return companies


def test_scout_runs_record_each_board_read_and_where_sent_postings_were_found(db, boards, scout):
    run = scout(found(listed_posting=1))
    reads = {r.board_slug: r for r in db.scalars(select(BoardRead))}
    assert set(reads) == {"acme", "globex", "initech"}  # an excluded company's board isn't read
    assert {slug: (r.roles, r.for_you, r.error) for slug, r in reads.items()} == {
        "acme": (3, 1, None),  # a role without Python and one only for the US don't count
        "globex": (None, None, "The board answered 404 Not Found"),
        "initech": (0, 0, None),
    }
    assert {r.run_id for r in reads.values()} == {run.id}
    sent = {s.link_key: (s.source, s.company_id) for s in db.scalars(select(SentPosting))}
    assert sent == {
        "ashby/acme/0b6a3a3e-1c1d-4f5e-9a8b-7c6d5e4f3a2b": ("Acme careers", boards["acme"].id),
        "https://feed.test/jobs/1": ("Feed", None),  # no posting id, so the whole link
    }


def test_statistics_show_how_each_board_does_and_where_jobs_come_from(db, boards, scout, client):
    scout(found(listed_posting=1))
    scout()  # nothing new to send, and Globex fails again
    client.post("/api/jobs", json={"company": "Initech", "title": "Data Engineer"})
    db.add(
        Company(user_id=boards["acme"].user_id, name="Soylent", name_key="soylent",
                board_kind="workable", board_slug="soylent")
    )  # fmt: skip
    db.commit()

    stats = client.get("/api/statistics").json()
    by_name = {b["company"]: b for b in stats["boards"]}
    assert list(by_name) == ["Acme", "Globex", "Initech", "Soylent"]
    acme = by_name["Acme"]
    assert (acme["state"], acme["roles"], acme["for_you"], acme["sent"]) == ("ok", 3, 1, 1)
    assert (acme["saved"]["jobs"], acme["saved"]["best_fit"]) == (1, 88)
    assert acme["board_url"] == "https://jobs.ashbyhq.com/acme"
    globex = by_name["Globex"]
    assert (globex["state"], globex["failed_reads"]) == ("can't read", 2)
    assert globex["error"] == "The board answered 404 Not Found"
    assert by_name["Initech"]["state"] == "no roles"
    assert (by_name["Soylent"]["state"], by_name["Soylent"]["read_at"]) == ("not read yet", None)

    totals = stats["totals"]
    assert totals["states"] == {"ok": 1, "can't read": 1, "no roles": 1, "not read yet": 1}
    assert (totals["boards"], totals["roles"], totals["for_you"]) == (4, 3, 1)
    assert (totals["sent"], totals["jobs"], totals["best_fit"]) == (1, 1, 88)

    sources = {s["name"]: s for s in stats["sources"]}
    boards_line = sources["Watched careers boards"]
    assert (boards_line["kind"], boards_line["sent"], boards_line["saved_from_sent"]) == (
        "boards", 1, 1,
    )  # fmt: skip
    feed = sources["Feed"]
    assert (feed["kind"], feed["sent"], feed["saved"]["jobs"]) == ("feed", 1, 0)
    by_hand = sources["Added by you"]
    assert (by_hand["kind"], by_hand["sent"], by_hand["saved"]["jobs"]) == ("you", None, 1)

    make_user(db, "alex")
    assert log_in("alex").get("/api/statistics").json()["boards"] == []


def test_failed_reads_count_from_the_last_good_read(db, boards, scout, client, monkeypatch):
    failing = prompt_builder.read_board
    scout()
    monkeypatch.setattr(
        prompt_builder,
        "read_board",
        lambda kind, slug, name: [] if slug == "globex" else failing(kind, slug, name),
    )
    scout()
    monkeypatch.setattr(prompt_builder, "read_board", failing)
    scout()
    globex = next(b for b in client.get("/api/statistics").json()["boards"] if b["key"] == "globex")
    assert (globex["state"], globex["failed_reads"]) == ("can't read", 1)


def test_a_board_claims_postings_sent_before_sends_noted_where_they_came_from(
    db, user, boards, scout, client, monkeypatch
):
    # Some boards link to the company's own site, so the migration couldn't match them.
    own_site = ["https://acme.test/careers/7", "https://acme.test/careers/8"]
    roles = [
        Posting(
            source="Acme careers",
            company="Acme",
            title=f"Python Engineer {n}",
            url=url,
            location="Remote (EU)",
            board_id=str(n),
            published_at=now(),
        )
        for n, url in enumerate(own_site, 7)
    ]
    listing = prompt_builder.read_board
    monkeypatch.setattr(
        prompt_builder,
        "read_board",
        lambda kind, slug, name: listing(kind, slug, name) + (roles if slug == "acme" else []),
    )
    alex = make_user(db, "alex")
    db.add_all(
        [
            SentPosting(user_id=user.id, link_key=own_site[0]),
            SentPosting(user_id=alex.id, link_key=own_site[0]),
            SentPosting(user_id=user.id, link_key=own_site[1], source="Feed"),
        ]
    )
    db.commit()
    scout()

    rows = db.execute(
        select(
            SentPosting.user_id, SentPosting.link_key, SentPosting.company_id, SentPosting.source
        )
        .where(SentPosting.link_key.in_(own_site))
        .order_by(SentPosting.user_id, SentPosting.link_key)
    )
    assert set(rows) == {
        (user.id, own_site[0], boards["acme"].id, "Acme careers"),
        (user.id, own_site[1], None, "Feed"),
        (alex.id, own_site[0], None, None),
    }
    acme = next(b for b in client.get("/api/statistics").json()["boards"] if b["key"] == "acme")
    assert acme["sent"] == 2  # the role sent in this run, and the one sent before


def test_a_board_counts_only_its_own_reads_after_it_changes(db, boards, scout, client):
    scout()
    boards["acme"].board_slug = "acme-labs"
    db.commit()
    acme = next(b for b in client.get("/api/statistics").json()["boards"] if b["key"] == "acme")
    assert (acme["state"], acme["roles"], acme["first_read_at"]) == ("not read yet", None, None)


def test_migration_links_postings_sent_from_boards_to_their_companies(db):
    config = Config("alembic.ini")
    command.downgrade(config, BEFORE)
    try:
        with engine.begin() as connection:
            user_id = connection.scalar(
                text(
                    "INSERT INTO users (username, password_hash, timezone, profile) "
                    "VALUES ('kim', 'x', 'UTC', '') RETURNING id"
                )
            )
            company_id = connection.scalar(
                text(
                    "INSERT INTO companies (user_id, name, name_key, board_kind, board_slug, "
                    "excluded, notes, created_at) VALUES (:user, 'Acme Labs', 'acmelabs', "
                    "'ashby', 'Acme-Labs', false, '', now()) RETURNING id"
                ),
                {"user": user_id},
            )
            for key in ("ashby/acme-labs/1a2b", "ashby/globex/3c4d", "feed.test/jobs/1"):
                connection.execute(
                    text(
                        "INSERT INTO sent_postings (user_id, link_key, sent_at) "
                        "VALUES (:user, :key, now())"
                    ),
                    {"user": user_id, "key": key},
                )
        command.upgrade(config, "head")
        # Not through the session, whose open transaction would keep the downgrade waiting.
        with engine.connect() as connection:
            query = text("SELECT link_key, source, company_id FROM sent_postings")
            rows = connection.execute(query)
            sent = {key: (source, company) for key, source, company in rows}
        assert sent == {
            "ashby/acme-labs/1a2b": ("Acme Labs careers", company_id),
            "ashby/globex/3c4d": (None, None),  # no watched company has that board
            "feed.test/jobs/1": (None, None),
        }
        command.downgrade(config, BEFORE)
    finally:
        command.upgrade(config, "head")
