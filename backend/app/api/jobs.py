from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, HttpUrl, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.schedules import RunSummary
from app.auth import CurrentUser, Db, get_owned
from app.jobs import ApplicationStatus, add_event, find_job, mark_posting, new_job, refresh_status
from app.links import clean_link, link_key
from app.models import Company, Job, JobEvent, Prompt, Run, User, now
from app.pay import pay_fit
from app.scout.schedule import ACTIVE, READ
from app.sources import web_link
from app.sources.career_boards import board_from_url, board_link

router = APIRouter(prefix="/jobs")

PASTED_LENGTH = 20_000  # as much as is kept of a posting read from its page


class JobSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    company: str
    company_key: str  # the company's page is /companies/<company_key>
    title: str
    url: str | None
    source: str
    source_url: str | None
    remote_rules: str | None
    pay_minimum: int | None
    pay_maximum: int | None
    pay_currency: str | None
    pay_period: str | None
    pay_minimum_eur: int | None
    pay_maximum_eur: int | None
    pay_notes: str | None
    profile_fit: int | None
    pay_fit: int | None = None  # from the user's expectations, worked out when read
    posting_status: str
    failed_checks: int
    removed_by_user: bool
    application_status: str
    follow_up_on: date | None
    created_at: datetime
    updated_at: datetime  # when anything about it last changed, by anyone
    company_excluded: bool = False


class Event(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    type: str
    actor: str
    occurred_at: datetime
    note: str | None
    run_id: int | None  # the run that made it


class Score(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    scored_at: datetime
    profile_fit: int
    rationale: str | None
    source: str
    provider: str | None
    model: str | None
    prompt_name: str | None
    run_id: int | None
    details: dict


class JobDetail(JobSummary):
    contract_type: str | None
    posted_on: date | None
    profile_fit_rationale: str | None
    last_checked_at: datetime | None
    details: dict
    notes: str
    events: list[Event]
    scores: list[Score]  # oldest first; the last is the job's profile fit
    reading: bool = False  # a read run for it is queued or running
    # The careers board the posting is on, and the one the company is watched on, if any.
    posting_board: str | None = None
    company_board: str | None = None
    posting_text: str | None
    posting_pasted_at: datetime | None  # set when the user pasted posting_text


class ReadIn(BaseModel):
    """How to read a job: which AI, and which prompt's criteria to judge it by, if any."""

    provider: Literal["claude", "codex"]
    model: str | None = None
    prompt_id: int | None = None

    @field_validator("model")
    @classmethod
    def plain_model_name(cls, value: str | None) -> str | None:
        # The name becomes a command-line argument, so it must not look like a flag.
        if value and value.startswith("-"):
            raise ValueError("Not a model name")
        return value or None


def _usable_link(url: HttpUrl | None) -> HttpUrl | None:
    if url and not web_link(str(url)):
        raise ValueError("This link's address isn't valid")
    return url


class NewJob(BaseModel):
    company: str
    title: str
    url: HttpUrl | None = None
    # The posting's text, pasted for a page that can't be read, such as LinkedIn's.
    posting_text: str | None = Field(None, max_length=PASTED_LENGTH)
    read: ReadIn | None = None  # also read its posting and score it, with this AI

    @field_validator("url")
    @classmethod
    def _usable_host(cls, url: HttpUrl | None) -> HttpUrl | None:
        return _usable_link(url)


class NewJobFromLink(ReadIn):
    url: HttpUrl

    @field_validator("url")
    @classmethod
    def _usable_host(cls, url: HttpUrl) -> HttpUrl | None:
        return _usable_link(url)


class PastedPosting(BaseModel):
    text: str = Field(max_length=PASTED_LENGTH)  # empty removes it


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


def _board(url: str | None) -> str | None:
    """The link to the careers board a link is on, written the way the app writes it."""
    board = board_from_url(url)
    return board_link(*board) if board else None


def _detail(db: Session, job: Job) -> JobDetail:
    """The job, saying whether it is being read, and whether its company is excluded or watched
    and on which board."""
    company = db.execute(
        select(Company.excluded, Company.board_kind, Company.board_slug).where(
            Company.user_id == job.user_id, Company.name_key == job.company_key
        )
    ).first()
    kind, slug = (company.board_kind, company.board_slug) if company else (None, None)
    reading = db.scalar(
        select(Run.id).where(Run.job_id == job.id, Run.trigger == READ, Run.status.in_(ACTIVE))
    )
    user = db.get(User, job.user_id)
    return JobDetail.model_validate(job).model_copy(
        update={
            "company_excluded": bool(company and company.excluded),
            "reading": bool(reading),
            # An embedded posting's board is only known once it has been looked up.
            "posting_board": _board(job.board_url or job.url),
            "company_board": board_link(kind, slug) if kind and slug else None,
            "pay_fit": pay_fit(job, user.pay_minimum, user.pay_target) if user else None,
        }
    )


def _paste(job: Job, text: str | None) -> None:
    """Keeps a posting's text the user pasted. Without one, readings fill it in again."""
    text = (text or "").strip()
    job.posting_text = text or None
    job.posting_pasted_at = now() if text else None


def _read_run(db: Session, user: User, body: ReadIn, **target: object) -> Run:
    if body.prompt_id is not None:
        get_owned(db, Prompt, body.prompt_id, user)
    run = Run(
        user_id=user.id,
        provider=body.provider,
        model=body.model,
        prompt_id=body.prompt_id,
        trigger=READ,
        **target,
    )
    db.add(run)
    return run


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
        .order_by(Job.profile_fit.desc().nulls_last(), Job.created_at.desc())
    )
    return [
        JobSummary.model_validate(job).model_copy(
            update={
                "company_excluded": is_excluded,
                "pay_fit": pay_fit(job, user.pay_minimum, user.pay_target),
            }
        )
        for job, is_excluded in rows
    ]


def _already_tracked(job: Job) -> HTTPException:
    return HTTPException(409, f"Already tracked as {job.company}: {job.title}")


@router.post("", status_code=201)
def add_job(body: NewJob, user: CurrentUser, db: Db) -> JobDetail:
    url = str(body.url) if body.url else None
    if existing := find_job(db, user.id, body.company, body.title, url):
        raise _already_tracked(existing)
    job = new_job(user.id, body.company, body.title, url, source="Added by you", details={})
    if body.posting_text:
        _paste(job, body.posting_text)
    add_event(job, "found", "you")
    db.add(job)
    try:
        db.flush()
    except IntegrityError as e:  # saved since it was looked up, such as by a scout
        db.rollback()
        if existing := find_job(db, user.id, body.company, body.title, url):
            raise _already_tracked(existing) from e
        raise
    if body.read and (url or job.posting_text):
        _read_run(db, user, body.read, job_id=job.id)
    db.commit()
    return _detail(db, job)


@router.post("/from-link", status_code=201)
def add_job_from_link(body: NewJobFromLink, user: CurrentUser, db: Db) -> RunSummary:
    """Queues a run that reads the posting, adds the job and scores it. A link to a job that is
    already saved reads that job again."""
    url = str(body.url)
    key = link_key(url)
    same_link = Job.link_key == key if key else Job.url == clean_link(url)
    job = db.scalar(select(Job).where(Job.user_id == user.id, same_link).limit(1))
    if db.scalar(
        select(Run.id).where(
            Run.user_id == user.id,
            Run.trigger == READ,
            Run.status.in_(ACTIVE),
            (Run.job_id == job.id) if job else (Run.url == url),
        )
    ):
        raise HTTPException(409, "This job is already being read")
    run = _read_run(db, user, body, job_id=job.id if job else None, url=url)
    db.commit()
    return RunSummary.model_validate(run)


@router.post("/{id}/read", status_code=201)
def read_job(id: int, body: ReadIn, user: CurrentUser, db: Db) -> RunSummary:
    """Reads the job's posting again with AI, and scores it."""
    job = get_owned(db, Job, id, user)
    if not job.url and not job.posting_text:
        raise HTTPException(422, "This job has no link or posting text to read")
    if db.scalar(
        select(Run.id).where(Run.job_id == job.id, Run.trigger == READ, Run.status.in_(ACTIVE))
    ):
        raise HTTPException(409, "This job is already being read")
    run = _read_run(db, user, body, job_id=job.id)
    db.commit()
    return RunSummary.model_validate(run)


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


@router.put("/{id}/posting-text")
def paste_posting(id: int, body: PastedPosting, user: CurrentUser, db: Db) -> JobDetail:
    """Saves a posting's text the user pasted, which Read with AI then reads instead of the
    link. Empty text removes it."""
    job = get_owned(db, Job, id, user)
    _paste(job, body.text)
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
