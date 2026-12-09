"""What the worker tells the user: failed runs, new jobs, a plan limit nearly used, follow-ups.

Only the worker writes notifications, and only the user marks them read."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Company, Job, JobEvent, Notification, Run, TailoredCv, User, now
from app.pay import pay_fit
from app.scout.schedule import POSTING_CHECK, READ, TAILOR, WEBSITE

PLAN_LIMIT_PERCENT = 80
# A follow-up date missed while the worker was down still counts for this long.
FOLLOW_UP_DAYS = 7
# Applications that are over, so their follow-up dates no longer matter.
CLOSED = ("rejected", "withdrawn", "not_proceeding")
PROVIDERS = {"claude": "Claude", "codex": "ChatGPT"}
BODY_LENGTH = 500  # the run itself keeps the whole error


def notify(
    db: Session,
    user_id: int,
    kind: str,
    title: str,
    body: str = "",
    *,
    run_id: int | None = None,
    job_id: int | None = None,
    dedupe_key: str | None = None,
) -> Notification | None:
    """Adds a notification, unless one with the same `dedupe_key` was already made."""
    if dedupe_key and db.scalar(
        select(Notification.id).where(
            Notification.user_id == user_id, Notification.dedupe_key == dedupe_key
        )
    ):
        return None
    notification = Notification(
        user_id=user_id,
        kind=kind,
        title=title,
        body=body,
        run_id=run_id,
        job_id=job_id,
        dedupe_key=dedupe_key,
    )
    db.add(notification)
    return notification


def after_run(db: Session, run: Run) -> None:
    """For a run that has finished and been saved."""
    if run.trigger == TAILOR:
        _tailored(db, run)
    elif run.trigger == READ:
        _read(db, run)
    elif run.trigger == WEBSITE:
        _website(db, run)
    elif run.status == "failed":
        name = "Posting check" if run.provider == POSTING_CHECK else "Scout run"
        error = (run.error or "No error message")[:BODY_LENGTH]
        notify(db, run.user_id, "run_failed", f"{name} failed", error, run_id=run.id)
    elif run.jobs_new:
        _new_jobs(db, run)
    if run.usage_after:
        _plan_limit(db, run, run.usage_after)


def _website(db: Session, run: Run) -> None:
    """Only a failure is worth telling: the company's page shows what was found."""
    if run.status != "failed":
        return
    company = db.get(Company, run.company_id) if run.company_id else None
    title = f"Reading {company.name if company else 'a company'}'s website failed"
    error = (run.error or "No error message")[:BODY_LENGTH]
    notify(db, run.user_id, "run_failed", title, error, run_id=run.id)


def _read(db: Session, run: Run) -> None:
    job = db.get(Job, run.job_id) if run.job_id else None
    where = f" {job.company}: {job.title}" if job else ""
    if run.status == "failed":
        error = (run.error or "No error message")[:BODY_LENGTH]
        title = f"Reading{where or ' a job'} failed"
        notify(db, run.user_id, "run_failed", title, error, run_id=run.id)
    elif job:
        added = "Added and read" if run.jobs_new else "Read"
        body = f"{_fits(job, run.user)}. {job.profile_fit_rationale or ''}".strip()[:BODY_LENGTH]
        notify(db, run.user_id, "job_read", f"{added}{where}", body, job_id=job.id)


def _fits(job: Job, user: User) -> str:
    """Such as "Profile fit 82, pay fit 70"."""
    pay = pay_fit(job, user.pay_minimum, user.pay_target)
    profile = "unknown" if job.profile_fit is None else job.profile_fit
    return f"Profile fit {profile}, pay fit {'unknown' if pay is None else pay}"


def _tailored(db: Session, run: Run) -> None:
    cv = db.scalar(select(TailoredCv).where(TailoredCv.run_id == run.id))
    job = db.get(Job, cv.job_id) if cv else None
    where = f" for {job.company}: {job.title}" if job else ""
    if run.status == "failed":
        error = (run.error or "No error message")[:BODY_LENGTH]
        notify(db, run.user_id, "run_failed", f"Picking a CV failed{where}", error, run_id=run.id)
    else:
        title = f"CV picked{where}"
        body = "Review the picks and make the PDF on the job's page."
        notify(db, run.user_id, "cv_picked", title, body, job_id=job.id if job else None)


def _new_jobs(db: Session, run: Run) -> None:
    # Only this worker's runs add scout events, one run at a time, so these are this run's.
    found = (
        select(Job)
        .join(Job.events)
        .where(
            Job.user_id == run.user_id,
            JobEvent.type == "found",
            JobEvent.actor == "scout",
            JobEvent.occurred_at >= run.started_at,
        )
        .order_by(Job.profile_fit.desc().nulls_last(), Job.id)
    )
    jobs = db.scalars(found).unique().all()
    count = run.jobs_new
    lines = [f"{job.title} at {job.company}, {_fits(job, run.user).lower()}" for job in jobs[:3]]
    if count > len(lines):
        lines.append(f"and {count - len(lines)} more")
    notify(
        db,
        run.user_id,
        "new_jobs",
        f"{count} new job{'s' if count > 1 else ''} found",
        "\n".join(lines),
        run_id=run.id,
        job_id=jobs[0].id if count == 1 and jobs else None,
    )


def _plan_limit(db: Session, run: Run, usage: dict) -> None:
    used = usage["used_percent"]
    if used < PLAN_LIMIT_PERCENT:
        return
    timezone = ZoneInfo(run.user.timezone)
    resets_at = usage.get("resets_at")
    resets = datetime.fromisoformat(resets_at).astimezone(timezone).date() if resets_at else None
    # Once per limit period: the day it resets names the period.
    period = resets or now().astimezone(timezone).date()
    provider = PROVIDERS.get(run.provider, run.provider)
    notify(
        db,
        run.user_id,
        "plan_limit",
        f"{used:g}% of the {provider} plan's limit is used",
        f"It resets on {_day(resets)}." if resets else "",
        run_id=run.id,
        dedupe_key=f"plan_limit:{run.provider}:{period}",
    )


def follow_ups_due(db: Session) -> None:
    """One notification per job and follow-up date, on that day in the user's timezone."""
    for user in db.scalars(select(User)).all():
        today = now().astimezone(ZoneInfo(user.timezone)).date()
        due = select(Job).where(
            Job.user_id == user.id,
            Job.follow_up_on.between(today - timedelta(days=FOLLOW_UP_DAYS), today),
            Job.application_status.not_in(CLOSED),
        )
        for job in db.scalars(due).all():
            day = job.follow_up_on
            notify(
                db,
                user.id,
                "follow_up",
                f"Follow up: {job.title} at {job.company}",
                f"The follow-up date was {_day(day)}." if day and day < today else "",
                job_id=job.id,
                dedupe_key=f"follow_up:{job.id}:{day}",
            )


def _day(day: date) -> str:
    return f"{day.day} {day:%b %Y}"
