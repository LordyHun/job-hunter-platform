"""Runs scheduled scouts one at a time, and checks saved postings once a day."""

import logging
import time
from datetime import timedelta

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.db import SessionLocal, engine
from app.models import Run, Schedule, User, now
from app.scout.prompt_builder import build_prompt
from app.scout.results import save_results
from app.scout.runners import claude, codex
from app.scout.schedule import ACTIVE, POSTING_CHECK, new_run, next_run
from app.sources.posting_check import check_postings

log = logging.getLogger("worker")

RUNNERS = {"claude": claude.run, "codex": codex.run}
WORKER_LOCK = 8_317_001  # any number, as long as nothing else uses it
POLL_SECONDS = 15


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
    if provider != "codex":
        return None  # `claude setup-token` logins aren't allowed to read their plan's limits
    try:
        return codex.plan_usage()
    except Exception as e:  # never worth failing a run for
        log.warning("Could not read the plan's limit: %r", e)
        return None


def ask_ai(db: Session, run: Run) -> None:
    brief = build_prompt(db, run)
    run.prompt_text = brief.text
    run.usage_before = plan_usage(run.provider)
    db.commit()
    run.raw_output = RUNNERS[run.provider](brief.text, run.model)
    db.commit()
    save_results(db, run, run.raw_output, brief.postings, brief.rechecks)


def execute(db: Session, run: Run) -> None:
    run.status, run.started_at = "running", now()
    db.commit()
    log.info("Run %s started with %s", run.id, run.provider)
    try:
        # First, so that the AI only has to recheck the pages this can't read.
        outcomes = check_postings(db, run.user)
        run.jobs_removed = outcomes["removed"]
        if run.provider == POSTING_CHECK:
            run.jobs_updated = outcomes["still open"]
            run.summary = " ".join(f"{k.capitalize()}: {n}." for k, n in outcomes.most_common())
        else:
            ask_ai(db, run)
        run.status = "succeeded"
    except Exception as e:
        log.exception("Run %s failed", run.id)
        db.rollback()
        run.status, run.error = "failed", str(e)[:2000]
    run.usage_after = plan_usage(run.provider)
    run.finished_at = now()
    db.commit()
    log.info("Run %s %s: %s new jobs", run.id, run.status, run.jobs_new)


def fail_interrupted_runs(db: Session) -> None:
    db.execute(
        update(Run)
        .where(Run.status == "running")
        .values(status="failed", error="Interrupted by a restart", finished_at=now())
    )
    db.commit()


def tick(db: Session) -> None:
    queue_due_schedules(db)
    queue_daily_checks(db)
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
        with SessionLocal() as db:
            fail_interrupted_runs(db)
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
