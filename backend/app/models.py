from datetime import UTC, date, datetime
from typing import ClassVar

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    UniqueConstraint,
    event,
    inspect,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    Session,
    mapped_column,
    relationship,
    validates,
)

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
    # What the user wants and how they can be hired, in their own words. Added to every prompt.
    # Their experience is in cv_profiles, cv_jobs and cv_roles.
    preferences: Mapped[str] = mapped_column(default="")
    # Gross euros per year, for each job's pay fit. Never sent to an AI.
    pay_minimum: Mapped[int | None]
    pay_target: Mapped[int | None]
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
    # The model asked for, or the CLI's default when None. Claude's answer replaces it with the
    # model's full name.
    model: Mapped[str | None]
    trigger: Mapped[str]  # "schedule", "manual", "tailor", "read" or "website"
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
    # How much of the AI plan's limit was used: used_percent, window_minutes, resets_at, and for
    # Claude its five-hour limit in short_limit. Claude runs have no usage_before.
    usage_before: Mapped[dict | None]
    usage_after: Mapped[dict | None]
    # A read run's job, or the link it reads when the job isn't saved yet.
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"))
    url: Mapped[str | None]
    # A website run's company. Its url is the website as it was when the run was queued.
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"))

    prompt: Mapped[Prompt | None] = relationship()
    user: Mapped[User] = relationship()


class Company(Base):
    """What the user keeps about a company: whether to watch its career board or exclude it, and
    its details. Jobs belong to it by `company_key`; a company that only appears on jobs has no
    row until something is saved about it."""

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

    # Written by the user. Reading the website fills in an empty summary and the logo.
    website: Mapped[str | None]
    summary: Mapped[str | None]
    headquarters: Mapped[str | None]
    size: Mapped[str | None]  # as written, such as "51-200 people"
    notes: Mapped[str] = mapped_column(default="", server_default="")
    # A review site's score, looked up and entered by hand: 0 to 5, with one decimal.
    rating: Mapped[float | None]
    review_count: Mapped[int | None]
    rating_checked_on: Mapped[date | None]
    rating_note: Mapped[str | None]  # such as where the score is from
    # A small PNG made by the app from the website's icon, never the file as fetched.
    logo: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    website_read_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=now, server_default=text("now()"))

    @validates("website")
    def _without_tracking(self, _column: str, url: str | None) -> str | None:
        return clean_link(url)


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
    # The advertised pay range, as published, and in euros per year (see app.pay).
    pay_minimum: Mapped[int | None]
    pay_maximum: Mapped[int | None]
    pay_currency: Mapped[str | None]
    pay_period: Mapped[str | None]  # year, month, week, day or hour
    pay_minimum_eur: Mapped[int | None]
    pay_maximum_eur: Mapped[int | None]
    pay_notes: Mapped[str | None]  # remarks such as equity, and pay that has no figures
    contract_type: Mapped[str | None]
    posted_on: Mapped[date | None]
    # How well the role fits the candidate's profile: skills, experience and seniority, not pay.
    profile_fit: Mapped[int | None]
    profile_fit_rationale: Mapped[str | None]
    posting_status: Mapped[str] = mapped_column(default="open")  # open, unverified, removed
    failed_checks: Mapped[int] = mapped_column(default=0)
    # Set when you mark a posting removed. Checks and scout runs then leave it alone.
    removed_by_user: Mapped[bool] = mapped_column(default=False)
    last_checked_at: Mapped[datetime | None]
    details: Mapped[dict] = mapped_column(default=dict)
    # The posting's text from a job feed, career board or page, for reading it and tailoring a CV
    # to it, or pasted by the user.
    posting_text: Mapped[str | None]
    # Set when the user pasted posting_text. Readings and scout runs then leave the text alone.
    posting_pasted_at: Mapped[datetime | None]
    # The posting on its career board, when `url` is the company's own page showing that board.
    board_url: Mapped[str | None]

    # Written only by the user, or by the import for a new job.
    application_status: Mapped[str] = mapped_column(default="new")
    follow_up_on: Mapped[date | None]
    notes: Mapped[str] = mapped_column(default="")

    created_at: Mapped[datetime] = mapped_column(default=now)
    # When anything about the job last changed: its fields or its timeline, by anyone. A check
    # that only finds the posting as it was doesn't count. Set on every flush (see below).
    updated_at: Mapped[datetime] = mapped_column(default=now)
    events: Mapped[list[JobEvent]] = relationship(
        back_populates="job",
        cascade="all, delete-orphan",
        order_by="JobEvent.occurred_at, JobEvent.id",
    )
    scores: Mapped[list[JobScore]] = relationship(
        back_populates="job",
        cascade="all, delete-orphan",
        order_by="JobScore.scored_at, JobScore.id",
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
    # The run that made this entry, so a run can list the jobs it found, removed or reopened.
    run_id: Mapped[int | None] = mapped_column(
        ForeignKey("runs.id", ondelete="SET NULL"), index=True
    )

    job: Mapped[Job] = relationship(back_populates="events")


class JobScore(Base):
    """One profile fit given to a job, kept so that the AIs' scores can be compared. The job's
    profile_fit is the latest of them."""

    __tablename__ = "job_scores"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    scored_at: Mapped[datetime] = mapped_column(default=now)
    profile_fit: Mapped[int]
    rationale: Mapped[str | None]
    source: Mapped[str]  # "scout", "read", "import", or "earlier" for scores from before
    provider: Mapped[str | None]  # claude or codex. None when it can't be told
    model: Mapped[str | None]  # None means the provider's default model
    prompt_name: Mapped[str | None]  # the criteria it was judged by, as named then
    run_id: Mapped[int | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"))
    # Matched skills, Missing and Seniority, as in jobs.details
    details: Mapped[dict] = mapped_column(default=dict)

    job: Mapped[Job] = relationship(back_populates="scores")


class SentPosting(Base):
    """A posting the scout has sent to the AI, so that it is judged once. A posting is known by
    its link: one reposted under a new link is new."""

    __tablename__ = "sent_postings"
    __table_args__ = (UniqueConstraint("user_id", "link_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    link_key: Mapped[str]
    run_id: Mapped[int | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"))
    sent_at: Mapped[datetime] = mapped_column(default=now)
    # Where it was found: the feed's name, or "<company> careers" with the watched company whose
    # board listed it. Unknown for postings sent before 2026-12-10, except boards' ones.
    source: Mapped[str | None]
    company_id: Mapped[int | None] = mapped_column(
        ForeignKey("companies.id", ondelete="SET NULL"), index=True
    )


class BoardRead(Base):
    """What a scout run found on a watched company's careers board, for the board statistics."""

    __tablename__ = "board_reads"
    __table_args__ = (Index("ix_board_reads_company_id_read_at", "company_id", "read_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"))
    run_id: Mapped[int | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"))
    read_at: Mapped[datetime] = mapped_column(default=now)
    # The board read, which the company may later change.
    board_kind: Mapped[str]
    board_slug: Mapped[str]
    roles: Mapped[int | None]  # None when the board couldn't be read
    # Roles that name one of the prompt's feed keywords and that Remote from doesn't leave out.
    for_you: Mapped[int | None]
    error: Mapped[str | None]


class Notification(Base):
    """Something to tell the user, written by the worker. Read ones are kept as a record."""

    __tablename__ = "notifications"
    __table_args__ = (UniqueConstraint("user_id", "dedupe_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str]  # run_failed, plan_limit, new_jobs, follow_up, cv_picked or job_read
    title: Mapped[str]
    body: Mapped[str] = mapped_column(default="")
    run_id: Mapped[int | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"))
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"))
    # Set when something must be told only once, such as a follow-up date.
    dedupe_key: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(default=now)
    # Written only by the user.
    read_at: Mapped[datetime | None]


class CvProfile(Base):
    """The candidate's detailed profile, in the shape of cv-gen's main.json.

    `contact` holds the name, address, phone, email and links, which only the PDF step reads:
    they are never sent to an AI. `candidate` holds the rest of main.json's candidate object.
    """

    __tablename__ = "cv_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    contact: Mapped[dict] = mapped_column(default=dict)
    candidate: Mapped[dict] = mapped_column(default=dict)
    updated_at: Mapped[datetime] = mapped_column(default=now, onupdate=now)


class CvJob(Base):
    """One past job, in the shape of a cv-gen job file. `slug` is its file name and ID."""

    __tablename__ = "cv_jobs"
    __table_args__ = (UniqueConstraint("user_id", "slug"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    slug: Mapped[str]
    sort_order: Mapped[int] = mapped_column(default=0)
    # Never put on a CV or sent to an AI.
    hidden: Mapped[bool] = mapped_column(default=False)
    content: Mapped[dict] = mapped_column(default=dict)
    updated_at: Mapped[datetime] = mapped_column(default=now, onupdate=now)


class CvRole(Base):
    """A base CV template: a cv-gen role file's selection, without its file paths."""

    __tablename__ = "cv_roles"
    __table_args__ = (UniqueConstraint("user_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str]  # the role file's name, such as "general"
    # One of cv-gen's bundled stylesheets, or None for its plain style.
    style: Mapped[str | None]
    # The role file's "role", "variant" and "pages".
    selection: Mapped[dict] = mapped_column(default=dict)


class TailoredCv(Base):
    """A CV picked for one job: an AI's choice of prepared items, which the user can change."""

    __tablename__ = "tailored_cvs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"))
    template: Mapped[str]  # the base template's name
    style: Mapped[str | None]
    # The posting as sent to the AI, kept so a choice can be understood later.
    posting_text: Mapped[str | None]
    # cv-gen's role shape: "role", "variant" and "pages". Empty until the AI has chosen.
    selection: Mapped[dict] = mapped_column(default=dict)
    # Why the AI chose as it did, and what the posting asks for that the profile lacks.
    ai_note: Mapped[str | None]
    # Items the AI named that don't exist or may not be used, and the renderer's layout warnings.
    warnings: Mapped[list[str]] = mapped_column(JSONB, default=list)
    pdf: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    pdf_made_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=now)


# A check that finds nothing new only moves `last_checked_at`, which isn't a change to the job.
NOT_CHANGES = {"last_checked_at", "updated_at"}


def _job_changed(job: Job) -> bool:
    for attribute in inspect(job).attrs:
        if attribute.key in NOT_CHANGES:
            continue
        history = attribute.history
        if attribute.key in ("events", "scores"):  # entries added or deleted
            if history.added or history.deleted:
                return True
        elif history.added and list(history.added) != list(history.deleted):
            return True
    return False


@event.listens_for(Session, "before_flush")
def _mark_updated(session: Session, _context: object, _instances: object) -> None:
    """Whoever changes a job, through whichever code, moves its `updated_at`."""
    changed = {o for o in session.dirty if isinstance(o, Job) and _job_changed(o)}
    for entry in (*session.new, *session.deleted):
        if isinstance(entry, JobEvent | JobScore) and entry.job is not None:
            changed.add(entry.job)
    for job in changed:
        if job not in session.new and job not in session.deleted:
            job.updated_at = now()
