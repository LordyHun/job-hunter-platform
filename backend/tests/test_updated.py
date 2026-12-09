"""Each job's `updated_at`: when anything about it last changed, by anyone."""

from datetime import UTC, datetime

from alembic import command
from alembic.config import Config
from sqlalchemy import text

from app.companies import rename_jobs
from app.db import engine
from app.jobs import add_event, record_check, record_score
from app.models import Job
from tests.test_jobs import make_job

LONG_AGO = datetime(2026, 1, 1, tzinfo=UTC)


def aged(db, job: Job) -> Job:
    job.updated_at = LONG_AGO
    db.commit()
    return job


def test_a_check_that_finds_the_posting_as_it_was_is_not_a_change(db, user):
    job = aged(db, make_job(db, user))
    record_check(job, "open", "posting check")
    record_check(job, "unclear", "scout")  # unverified now: a change
    db.commit()
    assert job.updated_at > LONG_AGO
    aged(db, job)
    record_check(job, "open", "posting check")  # open again: a change
    db.commit()
    assert job.updated_at > LONG_AGO
    aged(db, job)
    record_check(job, "open", "posting check")
    job.details = dict(job.details)  # the same values written again
    db.commit()
    assert job.last_checked_at
    assert job.last_checked_at > LONG_AGO
    assert job.updated_at == LONG_AGO


def test_a_removal_by_a_run_moves_it(db, user):
    job = aged(db, make_job(db, user))
    record_check(job, "removed", "posting check")
    db.commit()
    first = job.updated_at
    assert first > LONG_AGO  # not found once
    record_check(job, "removed", "posting check")
    db.commit()
    assert job.posting_status == "removed"
    assert job.updated_at > first


def test_timeline_entries_and_scores_move_it(db, user):
    job = aged(db, make_job(db, user))
    add_event(job, "note", "you", LONG_AGO, "Dated long ago, added now")
    db.commit()
    assert job.updated_at > LONG_AGO
    aged(db, job)
    record_score(job, job.profile_fit or 0, job.profile_fit_rationale, "scout")
    db.commit()
    assert job.updated_at > LONG_AGO
    aged(db, job)
    job.events.clear()
    db.commit()
    assert job.updated_at > LONG_AGO


def test_your_own_changes_move_it_and_the_api_shows_it(db, user, client):
    job = aged(db, make_job(db, user))
    response = client.patch(f"/api/jobs/{job.id}", json={"follow_up_on": None, "notes": "Call"})
    assert response.status_code == 200
    db.refresh(job)
    assert job.updated_at > LONG_AGO
    listed = client.get("/api/jobs").json()[0]
    assert datetime.fromisoformat(listed["updated_at"]) == job.updated_at


def test_renaming_a_company_moves_its_jobs(db, user):
    job = aged(db, make_job(db, user))
    rename_jobs(db, user.id, job.company_key, "acme rockets", "Acme Rockets")
    db.commit()
    db.refresh(job)
    assert job.updated_at > LONG_AGO


def test_migration_takes_the_latest_entry_but_never_the_future(db):
    config = Config("alembic.ini")
    command.downgrade(config, "d8f3a5b2c417")
    try:
        with engine.begin() as connection:
            user_id = connection.scalar(
                text(
                    "INSERT INTO users (username, password_hash, timezone, profile) "
                    "VALUES ('kim', 'x', 'UTC', '') RETURNING id"
                )
            )
            jobs = {}
            for company in ("Acme", "Globex", "Initech"):
                jobs[company] = connection.scalar(
                    text(
                        "INSERT INTO jobs (user_id, company, company_key, title, title_key, "
                        "source, posting_status, failed_checks, removed_by_user, details, "
                        "application_status, notes, created_at) VALUES (:u, :c, :c, 'Engineer', "
                        "'engineer', 'test', 'open', 0, false, '{}', 'new', '', "
                        "'2026-12-01T09:00:00Z') RETURNING id"
                    ),
                    {"u": user_id, "c": company},
                )
            for company, occurred in [
                ("Acme", "2026-12-03T10:00:00Z"),
                ("Acme", "2026-12-02T10:00:00Z"),
                ("Initech", "2999-01-01T00:00:00Z"),
            ]:
                connection.execute(
                    text(
                        "INSERT INTO job_events (job_id, type, actor, occurred_at) "
                        "VALUES (:j, 'posting_removed', 'posting check', :o)"
                    ),
                    {"j": jobs[company], "o": occurred},
                )
            connection.execute(
                text(
                    "INSERT INTO job_scores (job_id, scored_at, profile_fit, source, details) "
                    "VALUES (:j, '2026-12-04T10:00:00Z', 70, 'scout', '{}')"
                ),
                {"j": jobs["Acme"]},
            )
        command.upgrade(config, "head")
        with engine.connect() as connection:
            rows = connection.execute(text("SELECT company, updated_at FROM jobs")).all()
        updated: dict[str, datetime] = dict(rows)
        assert updated["Acme"] == datetime(2026, 12, 4, 10, tzinfo=UTC)
        assert updated["Globex"] == datetime(2026, 12, 1, 9, tzinfo=UTC)
        assert updated["Initech"] < datetime(2999, 1, 1, tzinfo=UTC)
    finally:
        command.upgrade(config, "head")
