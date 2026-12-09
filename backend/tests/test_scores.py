# ruff: noqa: F811 (fixtures imported from other test files)
from alembic import command
from alembic.config import Config
from sqlalchemy import select, text

from app import reading
from app.db import engine
from app.importer import import_tracker
from app.models import Job, JobScore, Prompt, Run
from app.scout import worker
from app.scout.schedule import READ
from tests import test_importer
from tests.test_reading import ai, web  # noqa: F401
from tests.test_scout import found, page_checks, scout  # noqa: F401


def read_with(db, user, provider: str, **values) -> Run:
    run = Run(user_id=user.id, provider=provider, trigger=READ, **values)
    db.add(run)
    db.commit()
    worker.execute(db, run)
    return run


def test_each_read_adds_a_score_with_its_ai_and_criteria(db, user, client, web, ai, monkeypatch):
    prompt = Prompt(user_id=user.id, name="Backend roles", body="Python backend")
    db.add(prompt)
    db.commit()
    web.pages["https://acme.test/jobs/1"] = "<div id=app></div>"
    first = read_with(
        db, user, "claude", url="https://acme.test/jobs/1", model="opus", prompt_id=prompt.id
    )
    assert first.status == "succeeded", first.error

    ai.answer(profile_fit=64, profile_fit_rationale="Less Python than asked")
    monkeypatch.setitem(reading.RUNNERS, "codex", reading.RUNNERS["claude"])
    second = read_with(db, user, "codex", job_id=first.job_id)
    assert second.status == "succeeded", second.error

    job = db.get_one(Job, first.job_id)
    assert job.profile_fit == 64  # the latest
    scores = client.get(f"/api/jobs/{job.id}").json()["scores"]
    assert [
        (s["source"], s["provider"], s["model"], s["prompt_name"], s["profile_fit"], s["run_id"])
        for s in scores
    ] == [
        ("read", "claude", "opus", "Backend roles", 81, first.id),
        ("read", "codex", None, None, 64, second.id),
    ]
    assert scores[0]["details"]["Seniority"] == "Matches yours"
    assert scores[1]["rationale"] == "Less Python than asked"


def test_a_scout_run_adds_a_score_each_time_it_judges_a_job(db, user, schedule, scout):
    scout(found(profile_fit=90))
    scout(found(profile_fit=85))
    job = db.scalars(select(Job)).one()
    assert [(s.source, s.provider, s.prompt_name, s.profile_fit) for s in job.scores] == [
        ("scout", "claude", "Scout", 90),
        ("scout", "claude", "Scout", 85),
    ]
    assert job.profile_fit == 85


def test_the_old_trackers_score_is_kept_as_imported(db, user, tmp_path, monkeypatch):
    rows = [{"Company": "Acme", "Title": "Engineer", "Fit Score": 77, "Fit Rationale": "Good"}]
    monkeypatch.setattr(test_importer, "ROWS", rows)
    list(import_tracker(db, user, test_importer.make_tracker(tmp_path / "tracker.xlsx")))
    db.commit()
    job = db.scalars(select(Job)).one()
    [score] = job.scores
    assert (score.source, score.provider, score.profile_fit, score.rationale) == (
        "import",
        None,
        77,
        "Good",
    )
    assert job.profile_fit == 77


PREVIOUS = "b4d1c9e7a206"


def test_migration_makes_each_existing_score_the_first_entry(db):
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
            prompt_id = connection.scalar(
                text(
                    "INSERT INTO prompts (user_id, name, body, feed_keywords) "
                    "VALUES (:u, 'Backend', '', '') RETURNING id"
                ),
                {"u": user_id},
            )
            jobs = {}
            for company, source, fit in [
                ("Acme", "Added by you", 70),
                ("Globex", "Old tracker", 60),
                ("Initech", "RemoteOK", 80),
                ("Umbrella", "RemoteOK", None),
            ]:
                jobs[company] = connection.scalar(
                    text(
                        "INSERT INTO jobs (user_id, company, company_key, title, title_key, "
                        "source, profile_fit, profile_fit_rationale, posting_status, "
                        "failed_checks, removed_by_user, details, application_status, notes, "
                        "created_at) VALUES (:u, :c, :c, 'Engineer', 'engineer', :s, :f, 'Why', "
                        "'open', 0, false, '{\"Seniority\": \"Matches yours\"}', 'new', '', "
                        "'2026-12-01T09:00:00Z') RETURNING id"
                    ),
                    {"u": user_id, "c": company, "s": source, "f": fit},
                )
            for status, provider, finished in [
                ("succeeded", "claude", "2026-12-02T10:00:00Z"),
                ("succeeded", "codex", "2026-12-03T10:00:00Z"),  # the latest gave the score
                ("failed", "claude", "2026-12-04T10:00:00Z"),
            ]:
                connection.execute(
                    text(
                        "INSERT INTO runs (user_id, provider, trigger, status, created_at, "
                        "finished_at, job_id, prompt_id, jobs_new, jobs_updated, jobs_removed) "
                        "VALUES (:u, :p, 'read', :st, now(), :fin, :j, :pr, 0, 0, 0)"
                    ),
                    {
                        "u": user_id,
                        "p": provider,
                        "st": status,
                        "fin": finished,
                        "j": jobs["Acme"],
                        "pr": prompt_id,
                    },
                )
        command.upgrade(config, "head")
        scores = {s.job.company: s for s in db.scalars(select(JobScore))}
        assert set(scores) == {"Acme", "Globex", "Initech"}
        acme = scores["Acme"]
        assert (acme.source, acme.provider, acme.prompt_name, acme.profile_fit) == (
            "read",
            "codex",
            "Backend",
            70,
        )
        assert acme.scored_at.isoformat().startswith("2026-12-03T10:00")
        assert acme.details == {"Seniority": "Matches yours"}
        assert (scores["Globex"].source, scores["Globex"].provider) == ("import", None)
        assert (scores["Initech"].source, scores["Initech"].provider) == ("earlier", None)
        assert scores["Initech"].scored_at.isoformat().startswith("2026-12-01T09:00")
        db.rollback()
    finally:
        command.upgrade(config, "head")
