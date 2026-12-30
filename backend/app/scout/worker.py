"""Runs scheduled scouts one at a time, and checks saved postings once a day."""

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app import companies, notifications, pay
from app.db import SessionLocal, engine
from app.models import Run, Schedule, TailoredCv, User, now
from app.reading import read_job
from app.scout.prompt_builder import build_prompt, remember_sent
from app.scout.results import save_results
from app.scout.runners import RunnerError, claude, codex, keep_answer
from app.scout.schedule import ACTIVE, POSTING_CHECK, READ, TAILOR, WEBSITE, new_run, next_run
from app.sources.posting_check import check_postings
from app.tailoring import tailor
from app.time_limits import RunTooLong, time_limit

log = logging.getLogger("worker")

RUNNERS = {"claude": claude.run, "codex": codex.run}
WORKER_LOCK = 8_317_001  # any number, as long as nothing else uses it
POLL_SECONDS = 15
# For everything a run does, so that nothing can hold up the worker for good. The AI's own
# limit, 45 minutes, is within it.
RUN_SECONDS = 90 * 60


def queue_due_schedules(db: Session) -> None:
    """After downtime, a schedule that missed several runs gets one, not all of them."""
    due = select(Schedule).where(Schedule.enabled, Schedule.next_run_at <= now())
    for schedule in db.scalars(due).all():
        schedule.next_run_at = next_run(schedule.cron, schedule.user.timezone)
        already_active = db.scalar(
            select(Run.id).where(Run.schedule_id == schedule.id, Run.status.in_(ACTIVE))
        )
        if not already_active:
            db.add(new_run(schedule, "schedule"))
        db.commit()


def queue_daily_checks(db: Session) -> None:
    """Scout runs check postings too, so this only fills the days without one."""
    yesterday = now() - timedelta(days=1)
    unchecked = or_(User.last_posting_check_at.is_(None), User.last_posting_check_at < yesterday)
    for user in db.scalars(select(User).where(unchecked)).all():
        user.last_posting_check_at = now()  # so that a failing check isn't repeated all day
        db.add(Run(user_id=user.id, provider=POSTING_CHECK, trigger="schedule"))
    db.commit()


def plan_usage(provider: str) -> dict | None:
    """ChatGPT's, which can be asked for at any time. Claude reports its usage only with an
    answer, so a Claude run keeps none from before and its answer's afterwards (keep_answer)."""
    if provider != "codex":
        return None
    try:
        return codex.plan_usage()
    except Exception as e:  # never worth failing a run for
        log.warning("Could not read the plan's limit: %r", e)
        return None


@contextmanager
def saving_notifications(db: Session) -> Iterator[None]:
    """Notifications are never worth failing a run for, or holding up the worker."""
    try:
        yield
        db.commit()
    except Exception:
        log.exception("Could not save notifications")
        db.rollback()


def ask_ai(db: Session, run: Run) -> None:
    brief = build_prompt(db, run)
    run.prompt_text = brief.text
    run.usage_before = plan_usage(run.provider)
    db.commit()
    answer = keep_answer(run, RUNNERS[run.provider](brief.text, run.model))
    db.commit()
    save_results(db, run, answer, brief.postings, brief.rechecks)
    remember_sent(db, run, brief.postings, brief.boards)


def scout(db: Session, run: Run) -> None:
    # First, so that the AI only has to recheck the pages this can't read.
    outcomes = check_postings(db, run.user, run)
    run.jobs_removed = outcomes["removed"]
    if run.provider == POSTING_CHECK:
        run.jobs_updated = outcomes["still open"]
        run.summary = " ".join(f"{k.capitalize()}: {n}." for k, n in outcomes.most_common())
    else:
        ask_ai(db, run)


def pick_cv(db: Session, run: Run) -> None:
    cv = db.scalar(select(TailoredCv).where(TailoredCv.run_id == run.id))
    if not cv:
        raise ValueError("The CV for this run was deleted")
    run.usage_before = plan_usage(run.provider)
    tailor(db, run, cv)


def convert_pay(db: Session, user_id: int) -> None:
    """Values in euros for pay whose currency's rate wasn't known when it was saved. Never worth
    failing a run for."""
    try:
        if converted := pay.convert_missing(db, user_id):
            log.info("Converted the pay of %s jobs to euros", converted)
        db.commit()
    except Exception:
        log.exception("Could not convert pay to euros")
        db.rollback()


def execute(db: Session, run: Run) -> None:
    run.status, run.started_at = "running", now()
    db.commit()
    convert_pay(db, run.user_id)
    log.info("Run %s started with %s", run.id, run.provider)
    try:
        with time_limit(RUN_SECONDS, RunTooLong(f"Stopped after {RUN_SECONDS // 60} minutes")):
            if run.trigger == TAILOR:
                pick_cv(db, run)
            elif run.trigger == READ:
                run.usage_before = plan_usage(run.provider)
                read_job(db, run)
            elif run.trigger == WEBSITE:
                companies.read_website(db, run)
            else:
                scout(db, run)
        run.status = "succeeded"
    except (Exception, RunTooLong) as e:
        db.rollback()  # first, because after a failed write even run.id can't be read
        log.exception("Run %s failed", run.id)
        # The database's own message, without the statement and all its values.
        error = e.orig if isinstance(e, DBAPIError) else e
        run.status, run.error = "failed", str(error)[:2000]
        if isinstance(e, RunnerError) and e.usage:
            run.usage_after = e.usage
    run.usage_after = plan_usage(run.provider) or run.usage_after
    run.finished_at = now()
    db.commit()
    log.info("Run %s %s: %s new jobs", run.id, run.status, run.jobs_new)
    with saving_notifications(db):
        notifications.after_run(db, run)


def fail_interrupted_runs(db: Session) -> None:
    """Only this worker runs them, one at a time inside tick, so one still running between ticks
    was cut off: by a restart, or by an error while saving how it ended. Left running, it would
    block its schedule and the Check postings button."""
    interrupted = db.scalars(select(Run).where(Run.status == "running")).all()
    for run in interrupted:
        run.status, run.error, run.finished_at = "failed", "Stopped before it finished", now()
    db.commit()
    for run in interrupted:
        with saving_notifications(db):
            notifications.after_run(db, run)


def tick(db: Session) -> None:
    fail_interrupted_runs(db)
    queue_due_schedules(db)
    queue_daily_checks(db)
    with saving_notifications(db):
        notifications.follow_ups_due(db)
    run = db.scalar(select(Run).where(Run.status == "queued").order_by(Run.id).limit(1))
    if run:
        execute(db, run)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    with engine.connect() as lock:
        while not lock.scalar(select(func.pg_try_advisory_lock(WORKER_LOCK))):
            log.info("Another worker is running; waiting for it to stop")
            lock.commit()
            time.sleep(30)
        lock.commit()
        log.info("Ready")
        while True:
            lock.scalar(select(1))  # fails if the lock was lost, so that Docker restarts us
            lock.commit()
            try:
                with SessionLocal() as db:
                    tick(db)
            except Exception:
                log.exception("Will try again")
            time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
