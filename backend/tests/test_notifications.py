import json
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app import notifications
from app.jobs import new_job
from app.models import Notification, Run, now
from app.scout import worker
from app.scout.runners import Answer, RunnerError
from app.scout.schedule import new_run
from app.sources import posting_check
from tests.conftest import make_user


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(posting_check, "check_posting", lambda url, boards: "unclear")


def found(company: str, fit: int) -> dict:
    return {
        "company": company,
        "title": "Engineer",
        "url": f"https://{company.lower()}.test/jobs/12345",
        "listed_posting": None,
        "remote_rules": None,
        "pay": {"low": None, "high": None, "currency": None, "period": None, "notes": None},
        "contract_type": None,
        "posted_on": None,
        "evidence": "Read the posting",
        "matched_skills": ["Python"],
        "missing_requirements": [],
        "seniority_fit": "matches",
        "profile_fit_rationale": "Python",
        "profile_fit": fit,
    }


@pytest.fixture
def scout(db, schedule, monkeypatch):
    """Runs the schedule once, with a fake AI that answers with these jobs or fails."""

    def run(*jobs: dict, error: str | None = None, usage: dict | None = None) -> Run:
        def ai(prompt: str, model: str | None) -> Answer:
            if error:
                raise RunnerError(error)
            return Answer(json.dumps({"summary": "Done", "jobs": jobs, "rechecks": []}))

        monkeypatch.setitem(worker.RUNNERS, schedule.provider, ai)
        monkeypatch.setattr(worker, "plan_usage", lambda provider: usage)
        row = new_run(schedule, "manual")
        db.add(row)
        db.commit()
        worker.execute(db, row)
        return row

    return run


def all_notifications(db) -> list[Notification]:
    return list(db.scalars(select(Notification).order_by(Notification.id)))


def test_a_failed_run_is_told_with_its_error(db, scout):
    run = scout(error="Claude is not logged in")
    [notification] = all_notifications(db)
    assert (notification.kind, notification.title) == ("run_failed", "Scout run failed")
    assert (notification.body, notification.run_id) == ("Claude is not logged in", run.id)
    assert notification.read_at is None


def test_new_jobs_are_told_best_fit_first(db, scout):
    scout(found("Acme", 70), found("Globex", 95), found("Initech", 80), found("Umbrella", 60))
    [notification] = all_notifications(db)
    assert (notification.kind, notification.title) == ("new_jobs", "4 new jobs found")
    assert notification.body.splitlines() == [
        "Engineer at Globex, profile fit 95, pay fit unknown",
        "Engineer at Initech, profile fit 80, pay fit unknown",
        "Engineer at Acme, profile fit 70, pay fit unknown",
        "and 1 more",
    ]
    assert notification.job_id is None

    scout(found("Acme", 70))  # seen before, so not new
    one = scout(found("Hooli", 85))
    assert [n.title for n in all_notifications(db)] == ["4 new jobs found", "1 new job found"]
    assert all_notifications(db)[-1].job_id is not None
    assert one.status == "succeeded"


def test_a_plan_limit_nearly_used_is_told_once_per_period(db, schedule, scout):
    schedule.provider = "codex"
    db.commit()
    week = {"used_percent": 85, "window_minutes": 10080, "resets_at": "2026-12-10T08:00:00+00:00"}
    scout(usage={**week, "used_percent": 79})
    scout(usage=week)
    scout(usage={**week, "used_percent": 92.5})
    scout(usage={**week, "used_percent": 81, "resets_at": "2026-12-17T08:00:00+00:00"})
    told = [(n.kind, n.title, n.body) for n in all_notifications(db)]
    assert told == [
        ("plan_limit", "85% of the ChatGPT plan's limit is used", "It resets on 10 Dec 2026."),
        ("plan_limit", "81% of the ChatGPT plan's limit is used", "It resets on 17 Dec 2026."),
    ]


def test_a_run_cut_off_is_told(db, user, schedule):
    run = new_run(schedule, "manual")
    run.status = "running"
    user.last_posting_check_at = now()
    db.add(run)
    db.commit()
    worker.tick(db)
    [notification] = all_notifications(db)
    assert (notification.kind, notification.run_id) == ("run_failed", run.id)
    assert notification.body == "Stopped before it finished"


def test_a_follow_up_is_told_once_on_its_day(db, user):
    today = now().astimezone(ZoneInfo(user.timezone)).date()
    jobs = {
        company: new_job(
            user.id,
            company,
            "Engineer",
            None,
            source="Added by you",
            follow_up_on=today + timedelta(days=days),
            application_status=status,
        )
        for company, days, status in [
            ("Acme", 0, "applied"),
            ("Globex", -3, "interviewing"),
            ("Initech", -8, "applied"),  # too long ago
            ("Hooli", 1, "applied"),  # not yet
            ("Umbrella", 0, "rejected"),  # over
        ]
    }
    db.add_all(jobs.values())
    db.commit()

    def check() -> list[str]:
        with worker.saving_notifications(db):
            notifications.follow_ups_due(db)
        return [n.title for n in all_notifications(db)]

    check()
    assert check() == ["Follow up: Engineer at Acme", "Follow up: Engineer at Globex"]
    late = all_notifications(db)[1]
    assert late.body.startswith("The follow-up date was ")
    assert (late.kind, late.job_id) == ("follow_up", jobs["Globex"].id)
    assert all_notifications(db)[0].body == ""

    jobs["Globex"].follow_up_on = today  # a new date is told again
    db.commit()
    assert check()[-1] == "Follow up: Engineer at Globex"
    assert len(all_notifications(db)) == 3


def test_notifications_never_fail_a_run_or_hold_up_the_worker(
    db, user, schedule, scout, monkeypatch
):
    def broken(*args):
        raise RuntimeError("bug")

    monkeypatch.setattr(notifications, "after_run", broken)
    monkeypatch.setattr(notifications, "follow_ups_due", broken)
    run = scout(found("Acme", 70))
    db.refresh(run)
    assert (run.status, run.jobs_new) == ("succeeded", 1)

    user.last_posting_check_at = now()
    queued = new_run(schedule, "manual")
    db.add(queued)
    db.commit()
    worker.tick(db)
    db.refresh(queued)
    assert queued.status == "succeeded"
    assert all_notifications(db) == []


def test_notifications_are_listed_and_marked_read(db, user, client):
    other = make_user(db, "kim")
    for title in ("First", "Second", "Third"):
        notifications.notify(db, user.id, "run_failed", title)
    notifications.notify(db, other.id, "run_failed", "Not yours")
    db.commit()

    listed = client.get("/api/notifications").json()
    assert listed["unread"] == 3
    assert [n["title"] for n in listed["items"]] == ["Third", "Second", "First"]

    first = listed["items"][-1]["id"]
    read = client.post(f"/api/notifications/{first}/read").json()
    assert read["read_at"] is not None
    assert client.post(f"/api/notifications/{first}/read").json()["read_at"] == read["read_at"]
    assert client.get("/api/notifications").json()["unread"] == 2

    not_yours = db.scalar(select(Notification.id).where(Notification.user_id == other.id))
    assert client.post(f"/api/notifications/{not_yours}/read").status_code == 404

    assert client.post("/api/notifications/read-all").status_code == 204
    assert client.get("/api/notifications").json()["unread"] == 0
    db.expire_all()
    assert db.scalar(select(Notification.read_at).where(Notification.user_id == other.id)) is None
