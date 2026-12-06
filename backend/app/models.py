from datetime import UTC, date, datetime
from typing import ClassVar

from sqlalchemy import DateTime, ForeignKey, Index, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, validates

from app.links import clean_link


def now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    type_annotation_map: ClassVar = {datetime: DateTime(timezone=True), dict: JSONB}


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]
    timezone: Mapped[str] = mapped_column(default="UTC")
    # Free text about the candidate, added to every scout prompt.
    profile: Mapped[str] = mapped_column(default="")
    last_posting_check_at: Mapped[datetime | None]


class Prompt(Base):
    __tablename__ = "prompts"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str]
    body: Mapped[str]
    # Comma-separated. Feed postings that mention none of these are ignored.
    feed_keywords: Mapped[str] = mapped_column(default="")
    # Comma-separated countries. When set, feed and board postings that clearly aren't remote
    # roles open to someone living in one of them are ignored.
    remote_from: Mapped[str] = mapped_column(default="", server_default="")


class Schedule(Base):
    __tablename__ = "schedules"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    prompt_id: Mapped[int] = mapped_column(ForeignKey("prompts.id", ondelete="CASCADE"))
    provider: Mapped[str]  # "claude" or "codex"
    model: Mapped[str | None]  # None means the provider's default
    cron: Mapped[str]  # in the user's timezone
    enabled: Mapped[bool] = mapped_column(default=True)
    next_run_at: Mapped[datetime | None]

    prompt: Mapped[Prompt] = relationship()
    user: Mapped[User] = relationship()


class Run(Base):
    """One scout run or posting check. Queued rows are the worker's to-do list."""

    __tablename__ = "runs"
    __table_args__ = (
        Index(
            "one_active_run_per_schedule",
            "schedule_id",
            unique=True,
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    schedule_id: Mapped[int | None] = mapped_column(ForeignKey("schedules.id", ondelete="SET NULL"))
    prompt_id: Mapped[int | None] = mapped_column(ForeignKey("prompts.id", ondelete="SET NULL"))
    provider: Mapped[str]  # claude, codex, or "posting check", which uses no AI
    model: Mapped[str | None]
    trigger: Mapped[str]  # "schedule" or "manual"
    status: Mapped[str] = mapped_column(default="queued")  # queued, running, succeeded, failed
    created_at: Mapped[datetime] = mapped_column(default=now)
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    prompt_text: Mapped[str | None]
    raw_output: Mapped[str | None]
    summary: Mapped[str | None]
    error: Mapped[str | None]
    jobs_new: Mapped[int] = mapped_column(default=0)
    jobs_updated: Mapped[int] = mapped_column(default=0)
    jobs_removed: Mapped[int] = mapped_column(default=0)
    # How much of the AI plan's limit was used: used_percent, window_minutes, resets_at
    usage_before: Mapped[dict | None]
    usage_after: Mapped[dict | None]

    prompt: Mapped[Prompt | None] = relationship()
    user: Mapped[User] = relationship()


class Company(Base):
    """A company to watch (it has a career board) or to exclude."""

    __tablename__ = "companies"
    __table_args__ = (UniqueConstraint("user_id", "name_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str]
    name_key: Mapped[str]
    board_kind: Mapped[str | None]
    board_slug: Mapped[str | None]
    excluded: Mapped[bool] = mapped_column(default=False)
    excluded_reason: Mapped[str | None]


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (UniqueConstraint("user_id", "company_key", "title_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))

    # Written by the scout, posting checks and the import.
    company: Mapped[str]
    company_key: Mapped[str]
    title: Mapped[str]
    title_key: Mapped[str]
    url: Mapped[str | None]
    link_key: Mapped[str | None]
    source: Mapped[str]
    source_url: Mapped[str | None]  # job feeds require a link back to their own page
    remote_rules: Mapped[str | None]
    compensation: Mapped[str | None]
    contract_type: Mapped[str | None]
    posted_on: Mapped[date | None]
    fit_score: Mapped[int | None]
    fit_rationale: Mapped[str | None]
    posting_status: Mapped[str] = mapped_column(default="open")  # open, unverified, removed
    failed_checks: Mapped[int] = mapped_column(default=0)
    # Set when you mark a posting removed. Checks and scout runs then leave it alone.
    removed_by_user: Mapped[bool] = mapped_column(default=False)
    last_checked_at: Mapped[datetime | None]
    details: Mapped[dict] = mapped_column(default=dict)

    # Written only by the user, or by the import for a new job.
    application_status: Mapped[str] = mapped_column(default="new")
    follow_up_on: Mapped[date | None]
    notes: Mapped[str] = mapped_column(default="")

    created_at: Mapped[datetime] = mapped_column(default=now)
    events: Mapped[list[JobEvent]] = relationship(
        back_populates="job",
        cascade="all, delete-orphan",
        order_by="JobEvent.occurred_at, JobEvent.id",
    )

    @validates("url", "source_url")
    def _without_tracking(self, _column: str, url: str | None) -> str | None:
        """However a link is saved, its tracking parameters are left out."""
        return clean_link(url)


class JobEvent(Base):
    __tablename__ = "job_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    type: Mapped[str]
    actor: Mapped[str]  # "you", "scout", "posting check" or "import"
    occurred_at: Mapped[datetime] = mapped_column(default=now)
    note: Mapped[str | None]

    job: Mapped[Job] = relationship(back_populates="events")


class Notification(Base):
    """Something to tell the user, written by the worker. Read ones are kept as a record."""

    __tablename__ = "notifications"
    __table_args__ = (UniqueConstraint("user_id", "dedupe_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str]  # run_failed, plan_limit, new_jobs or follow_up
    title: Mapped[str]
    body: Mapped[str] = mapped_column(default="")
    run_id: Mapped[int | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"))
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"))
    # Set when something must be told only once, such as a follow-up date.
    dedupe_key: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(default=now)
    # Written only by the user.
    read_at: Mapped[datetime | None]
