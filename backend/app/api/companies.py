"""Companies by their key, the name with legal forms and spelling ignored, as jobs refer to them.
A company that only appears on jobs has no row until something is saved about it."""

from datetime import date, datetime
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import companies
from app.auth import CurrentUser, Db
from app.identity import company_key
from app.models import Company, Run, User, now
from app.scout.schedule import ACTIVE, WEBSITE
from app.sources import web_link
from app.sources.career_boards import board_from_url, board_link

router = APIRouter(prefix="/companies")

BOARDS = "Ashby, Greenhouse, Lever, Personio, Teamtailor or Workable"


def _text(value: str | None) -> str | None:
    return (value or "").strip() or None


class CompanyIn(BaseModel):
    """A company's fields. Adding by name updates the company of that name, and only the fields
    given; editing sets them all."""

    name: str = Field(min_length=1)
    board_url: str | None = None
    excluded: bool = False
    excluded_reason: str | None = None
    website: str | None = None
    summary: str | None = None
    headquarters: str | None = None
    size: str | None = None
    notes: str = ""
    rating: float | None = Field(None, ge=0, le=5)
    review_count: int | None = Field(None, ge=0)
    rating_checked_on: date | None = None
    rating_note: str | None = None

    @field_validator("name")
    @classmethod
    def _named(cls, value: str) -> str:
        if not company_key(value.strip()):
            raise ValueError("Enter the company's name")
        return value.strip()

    @field_validator(
        "board_url", "excluded_reason", "summary", "headquarters", "size", "rating_note"
    )
    @classmethod
    def _optional(cls, value: str | None) -> str | None:
        return _text(value)

    @field_validator("website")
    @classmethod
    def _website(cls, value: str | None) -> str | None:
        if not (value := _text(value)):
            return None
        if "://" not in value:
            value = f"https://{value}"
        if not web_link(value):
            raise ValueError("Enter the website's address, such as https://acme.com")
        return value

    @field_validator("board_url")
    @classmethod
    def _board(cls, value: str | None) -> str | None:
        if value and not board_from_url(value):
            raise ValueError(f"Use an {BOARDS} careers link")
        return value

    @field_validator("rating")
    @classmethod
    def _one_decimal(cls, value: float | None) -> float | None:
        return None if value is None else round(value, 1)


class CompanySummary(BaseModel):
    key: str
    id: int | None  # None for a company that only appears on jobs
    name: str
    saved: bool
    board_kind: str | None = None
    board_slug: str | None = None
    board_url: str | None = None
    excluded: bool = False
    excluded_reason: str | None = None
    website: str | None = None
    has_logo: bool = False
    rating: float | None = None
    rating_checked_on: date | None = None
    jobs: int = 0
    open_postings: int = 0
    applications: int = 0


class CompanyJob(BaseModel):
    id: int
    company: str
    title: str
    posting_status: str
    application_status: str
    profile_fit: int | None
    created_at: datetime


class Stats(BaseModel):
    jobs: int
    open_postings: int
    removed_postings: int
    days_live_median: float | None
    days_live_known: int
    open_days_median: float | None
    applications: int
    replies: int
    reply_days_median: float | None
    waiting: int
    ghosted: int


class CompanyDetail(CompanySummary):
    summary: str | None = None
    headquarters: str | None = None
    size: str | None = None
    notes: str = ""
    review_count: int | None = None
    rating_note: str | None = None
    website_read_at: datetime | None = None
    reading_website: bool = False  # a website run for it is queued or running
    created_at: datetime | None = None
    stats: Stats
    job_list: list[CompanyJob]


def _find(db: Session, user: User, key: str) -> Company | None:
    return db.scalar(select(Company).where(Company.user_id == user.id, Company.name_key == key))


def _summary(listed: companies.Listed) -> CompanySummary:
    counts = {
        "jobs": listed.jobs,
        "open_postings": listed.open_postings,
        "applications": listed.applications,
    }
    c = listed.company
    if not c:
        return CompanySummary(key=listed.key, id=None, name=listed.name, saved=False, **counts)
    board = c.board_kind and c.board_slug and board_link(c.board_kind, c.board_slug)
    return CompanySummary(
        key=listed.key,
        id=c.id,
        name=c.name,
        saved=True,
        board_kind=c.board_kind,
        board_slug=c.board_slug,
        board_url=board or None,
        excluded=c.excluded,
        excluded_reason=c.excluded_reason,
        website=c.website,
        has_logo=listed.has_logo,
        rating=c.rating,
        rating_checked_on=c.rating_checked_on,
        **counts,
    )


def _detail(db: Session, user: User, key: str) -> CompanyDetail:
    company = _find(db, user, key)
    jobs = companies.company_jobs(db, user.id, key)
    if not company and not jobs:
        raise HTTPException(404, "No such company")
    name = company.name if company else jobs[0].company
    today = now().astimezone(ZoneInfo(user.timezone)).date()
    figures = companies.stats(jobs, today)
    listed = companies.Listed(
        key,
        name,
        company,
        has_logo=bool(company and company.logo),
        jobs=figures.jobs,
        open_postings=figures.open_postings,
        applications=figures.applications,
    )
    base = _summary(listed).model_dump()
    extra: dict = {}
    if company:
        reading = db.scalar(
            select(Run.id).where(
                Run.company_id == company.id, Run.trigger == WEBSITE, Run.status.in_(ACTIVE)
            )
        )
        extra = {
            "summary": company.summary,
            "headquarters": company.headquarters,
            "size": company.size,
            "notes": company.notes,
            "review_count": company.review_count,
            "rating_note": company.rating_note,
            "website_read_at": company.website_read_at,
            "reading_website": bool(reading),
            "created_at": company.created_at,
        }
    return CompanyDetail(
        **base,
        **extra,
        stats=Stats(**vars(figures)),
        job_list=[CompanyJob.model_validate(j, from_attributes=True) for j in jobs],
    )


def _apply(company: Company, body: CompanyIn, fields: set[str]) -> None:
    for field in fields - {"name", "board_url", "excluded", "excluded_reason"}:
        setattr(company, field, getattr(body, field))
    if "board_url" in fields:
        board = board_from_url(body.board_url)
        company.board_kind, company.board_slug = board or (None, None)
    if "excluded" in fields:
        company.excluded = body.excluded
    if "excluded_reason" in fields or "excluded" in fields:
        company.excluded_reason = body.excluded_reason if company.excluded else None


@router.get("")
def list_companies(user: CurrentUser, db: Db) -> list[CompanySummary]:
    """Saved companies, and the ones that so far only appear on jobs."""
    return [_summary(c) for c in companies.list_companies(db, user.id)]


@router.post("")
def save_company(body: CompanyIn, user: CurrentUser, db: Db) -> CompanyDetail:
    """Adds a company, or updates the given fields of the one with the same name."""
    key = company_key(body.name)
    company = _find(db, user, key)
    if not company:
        company = Company(user_id=user.id, name=body.name, name_key=key)
        db.add(company)
    _apply(company, body, body.model_fields_set - {"name"})
    db.commit()
    return _detail(db, user, key)


@router.get("/{key}")
def get_company(key: str, user: CurrentUser, db: Db) -> CompanyDetail:
    return _detail(db, user, key)


@router.put("/{key}")
def edit_company(key: str, body: CompanyIn, user: CurrentUser, db: Db) -> CompanyDetail:
    """Sets every field. A new name moves the company's jobs to it too."""
    company = _find(db, user, key)
    if not company and not companies.company_jobs(db, user.id, key):
        raise HTTPException(404, "No such company")
    new_key = company_key(body.name)
    if new_key != key:
        try:
            companies.rename_jobs(db, user.id, key, new_key, body.name)
        except companies.NameTaken as e:
            db.rollback()
            raise HTTPException(409, str(e)) from e
    if not company:
        company = Company(user_id=user.id, name=body.name, name_key=new_key)
        db.add(company)
    company.name, company.name_key = body.name, new_key
    _apply(company, body, set(CompanyIn.model_fields) - {"name"})
    db.commit()
    return _detail(db, user, new_key)


@router.delete("/{key}", status_code=204)
def delete_company(
    key: str, user: CurrentUser, db: Db, jobs: Literal["keep", "delete"] = "keep"
) -> None:
    """Forgets what was saved about the company. Its jobs stay, and so does the company in the
    list while it has any, unless they are deleted too."""
    company = _find(db, user, key)
    removed = companies.delete_jobs(db, user.id, key) if jobs == "delete" else 0
    if not company and not removed:
        raise HTTPException(404, "No such company")
    if company:
        db.delete(company)
    db.commit()


@router.post("/{key}/read-website")
def read_website(key: str, user: CurrentUser, db: Db) -> CompanyDetail:
    """Queues a run that fills in the logo, and an empty summary, from the company's website."""
    company = _find(db, user, key)
    if not company or not company.website:
        raise HTTPException(422, "Save the company's website first")
    active = db.scalar(
        select(Run.id).where(
            Run.company_id == company.id, Run.trigger == WEBSITE, Run.status.in_(ACTIVE)
        )
    )
    if not active:
        db.add(
            Run(
                user_id=user.id,
                provider=WEBSITE,
                trigger=WEBSITE,
                company_id=company.id,
                url=company.website,
            )
        )
        db.commit()
    return _detail(db, user, key)


@router.get("/{key}/logo")
def logo(key: str, user: CurrentUser, db: Db) -> Response:
    """Always a PNG the app drew itself from the fetched image."""
    company = _find(db, user, key)
    if not company or not company.logo:
        raise HTTPException(404, "No logo")
    return Response(
        company.logo,
        media_type="image/png",
        headers={
            "Cache-Control": "private, no-cache",
            "Content-Security-Policy": "default-src 'none'",
            "X-Content-Type-Options": "nosniff",
        },
    )
