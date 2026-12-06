from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, HttpUrl, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import CurrentUser, Db, get_owned
from app.jobs import ApplicationStatus, add_event, find_job, mark_posting, new_job, refresh_status
from app.models import Company, Job, JobEvent
from app.sources import web_link

router = APIRouter(prefix="/jobs")


class JobSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    company: str
    title: str
    url: str | None
    source: str
    source_url: str | None
    remote_rules: str | None
    compensation: str | None
    fit_score: int | None
    posting_status: str
    failed_checks: int
    removed_by_user: bool
    application_status: str
    follow_up_on: date | None
    created_at: datetime
    company_excluded: bool = False


class Event(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    type: str
    actor: str
    occurred_at: datetime
    note: str | None


class JobDetail(JobSummary):
    contract_type: str | None
    posted_on: date | None
    fit_rationale: str | None
    last_checked_at: datetime | None
    details: dict
    notes: str
    events: list[Event]


class NewJob(BaseModel):
    company: str
    title: str
    url: HttpUrl | None = None

    @field_validator("url")
    @classmethod
    def _usable_host(cls, url: HttpUrl | None) -> HttpUrl | None:
        if url and not web_link(str(url)):
            raise ValueError("This link's address isn't valid")
        return url


class JobUpdate(BaseModel):
    follow_up_on: date | None
    notes: str


class PostingChange(BaseModel):
    status: Literal["open", "removed"]
    note: str | None = None


class NewEvent(BaseModel):
    type: ApplicationStatus | Literal["note"]
    occurred_at: AwareDatetime | None = None
    note: str | None = None


def _detail(db: Session, job: Job) -> JobDetail:
    """The job, saying whether its company is excluded."""
    excluded = db.scalar(
        select(Company.excluded).where(
            Company.user_id == job.user_id, Company.name_key == job.company_key
        )
    )
    return JobDetail.model_validate(job).model_copy(update={"company_excluded": bool(excluded)})


@router.get("")
def list_jobs(user: CurrentUser, db: Db) -> list[JobSummary]:
    excluded = (
        select(Company.id)
        .where(Company.user_id == user.id, Company.name_key == Job.company_key, Company.excluded)
        .exists()
    )
    rows = db.execute(
        select(Job, excluded)
        .where(Job.user_id == user.id)
        .order_by(Job.fit_score.desc().nulls_last(), Job.created_at.desc())
    )
    return [
        JobSummary.model_validate(job).model_copy(update={"company_excluded": is_excluded})
        for job, is_excluded in rows
    ]


@router.post("", status_code=201)
def add_job(body: NewJob, user: CurrentUser, db: Db) -> JobDetail:
    url = str(body.url) if body.url else None
    if existing := find_job(db, user.id, body.company, body.title, url):
        raise HTTPException(409, f"Already tracked as {existing.company}: {existing.title}")
    job = new_job(user.id, body.company, body.title, url, source="Added by you", details={})
    add_event(job, "found", "you")
    db.add(job)
    db.commit()
    return _detail(db, job)


@router.get("/{id}")
def get_job(id: int, user: CurrentUser, db: Db) -> JobDetail:
    return _detail(db, get_owned(db, Job, id, user))


@router.patch("/{id}")
def update_job(id: int, body: JobUpdate, user: CurrentUser, db: Db) -> JobDetail:
    job = get_owned(db, Job, id, user)
    job.follow_up_on = body.follow_up_on
    job.notes = body.notes
    db.commit()
    return _detail(db, job)


@router.put("/{id}/posting")
def set_posting(id: int, body: PostingChange, user: CurrentUser, db: Db) -> JobDetail:
    job = get_owned(db, Job, id, user)
    mark_posting(job, body.status, body.note)
    db.commit()
    return _detail(db, job)


@router.post("/{id}/events", status_code=201)
def create_event(id: int, body: NewEvent, user: CurrentUser, db: Db) -> JobDetail:
    job = get_owned(db, Job, id, user)
    add_event(job, body.type, "you", body.occurred_at, body.note)
    db.commit()
    db.refresh(job)  # puts a backdated event in its place on the timeline
    return _detail(db, job)


@router.delete("/{id}/events/{event_id}")
def delete_event(id: int, event_id: int, user: CurrentUser, db: Db) -> JobDetail:
    job = get_owned(db, Job, id, user)
    event = db.get(JobEvent, event_id)
    if event not in job.events:
        raise HTTPException(404, "Not found")
    if event.type.startswith("posting_"):
        raise HTTPException(409, "Mark the posting as open or removed instead")
    job.events.remove(event)
    refresh_status(job)
    db.commit()
    return _detail(db, job)
