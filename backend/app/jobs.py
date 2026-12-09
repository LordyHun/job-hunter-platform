"""Finding jobs and recording what happens to them."""

from datetime import datetime
from typing import Literal, get_args

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.identity import company_key, title_key
from app.links import link_key
from app.models import Job, JobEvent, JobScore, Run, now

ApplicationStatus = Literal[
    "new", "interested", "applied", "screening", "interviewing", "offer",
    "rejected", "ghosted", "withdrawn", "not_proceeding",
]  # fmt: skip
STATUSES: tuple[str, ...] = get_args(ApplicationStatus)
CheckResult = Literal["open", "removed", "unclear"]


def find_job(db: Session, user_id: int, company: str, title: str, url: str | None) -> Job | None:
    """Same company, plus the same posting id in the link or the same title."""
    same_company = db.scalars(
        select(Job).where(Job.user_id == user_id, Job.company_key == company_key(company))
    ).all()
    key = link_key(url)
    by_url = next((j for j in same_company if key and j.link_key == key), None)
    return by_url or next((j for j in same_company if j.title_key == title_key(title)), None)


def new_job(user_id: int, company: str, title: str, url: str | None, **values) -> Job:
    return Job(
        user_id=user_id,
        company=company,
        company_key=company_key(company),
        title=title,
        title_key=title_key(title),
        url=url,
        link_key=link_key(url),
        **values,
    )


def add_event(
    job: Job,
    type: str,
    actor: str,
    occurred_at: datetime | None = None,
    note: str | None = None,
    run: Run | None = None,
) -> JobEvent:
    event = JobEvent(
        type=type,
        actor=actor,
        occurred_at=occurred_at or now(),
        note=note or None,
        run_id=run.id if run else None,
    )
    job.events.append(event)
    refresh_status(job)
    return event


def record_score(
    job: Job,
    score: int,
    rationale: str | None,
    source: str,
    run: Run | None = None,
    details: dict | None = None,
    scored_at: datetime | None = None,
) -> JobScore:
    """Makes this the job's profile fit, and keeps it in the job's score history with the AI and
    criteria that gave it."""
    score = min(max(score, 0), 100)
    job.profile_fit, job.profile_fit_rationale = score, rationale
    entry = JobScore(
        scored_at=scored_at or now(),
        profile_fit=score,
        rationale=rationale,
        source=source,
        provider=run.provider if run else None,
        model=run.model if run else None,
        prompt_name=run.prompt.name if run and run.prompt else None,
        run_id=run.id if run else None,
        details=details or {},
    )
    job.scores.append(entry)
    return entry


def refresh_status(job: Job) -> None:
    """The application status is whatever the latest status event says."""
    statuses = [e for e in job.events if e.type in STATUSES]
    latest = sorted(statuses, key=lambda e: e.occurred_at)[-1:]
    job.application_status = latest[0].type if latest else "new"


def mark_posting(job: Job, status: Literal["open", "removed"], note: str | None = None) -> None:
    """Your word about a posting. A posting you removed stays removed until you reopen it."""
    if status == "removed":
        if job.posting_status != "removed" or not job.removed_by_user:
            add_event(job, "posting_removed", "you", note=note)
        job.posting_status, job.removed_by_user = "removed", True
        return
    if job.posting_status == "removed":
        add_event(job, "posting_reopened", "you", note=note)
    job.posting_status, job.removed_by_user, job.failed_checks = "open", False, 0


def record_check(
    job: Job, result: CheckResult, actor: str, note: str | None = None, run: Run | None = None
) -> None:
    """A posting counts as removed only after two checks in a row say so."""
    if job.removed_by_user:
        return
    if result == "unclear":
        # Some pages only load in a real browser. Those jobs keep their old last_checked_at,
        # which is how the next scout run knows to look at them.
        if actor == "scout":
            job.last_checked_at = now()
            job.posting_status = "unverified"
        return
    job.last_checked_at = now()
    if result == "open":
        if job.posting_status == "removed":
            add_event(job, "posting_reopened", actor, note=note, run=run)
        job.posting_status = "open"
        job.failed_checks = 0
        return
    job.failed_checks += 1
    if job.failed_checks >= 2 and job.posting_status != "removed":
        job.posting_status = "removed"
        add_event(job, "posting_removed", actor, note=note, run=run)
