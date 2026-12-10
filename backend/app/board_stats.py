"""Figures for the Statistics page: how each watched careers board does, and where jobs come from.

Every scout run records what each watched board listed (`board_reads`) and where each posting it
sent was found (`sent_postings`). A job counts for the board or feed whose posting it was saved
from, found by the posting's link.
"""

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from statistics import median
from typing import Literal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.models import BoardRead, Company, Job, SentPosting
from app.scout.prompt_builder import sent_key

State = Literal["ok", "not read yet", "can't read", "no roles", "nothing for you"]
SourceKind = Literal["boards", "feed", "ai", "you", "import"]

APPLIED_NOT = ("new", "interested")  # any other status means you applied
BOARDS = "Watched careers boards"
# What the scout saves as a job's source when the AI found it with its own web search.
AI_PROVIDERS = {"claude": "Claude's own search", "codex": "ChatGPT's own search"}
NOT_SENT: dict[str, SourceKind] = {"Added by you": "you", "Old tracker": "import"}


@dataclass
class JobFigures:
    jobs: int = 0
    open: int = 0
    applied: int = 0
    best_fit: int | None = None
    median_fit: float | None = None
    last_found_at: datetime | None = None

    @classmethod
    def of(cls, jobs: Iterable[Job]) -> JobFigures:
        listed = list(jobs)
        fits = [j.profile_fit for j in listed if j.profile_fit is not None]
        return cls(
            jobs=len(listed),
            open=sum(j.posting_status != "removed" for j in listed),
            applied=sum(j.application_status not in APPLIED_NOT for j in listed),
            best_fit=max(fits, default=None),
            median_fit=round(median(fits), 1) if fits else None,
            last_found_at=max((j.created_at for j in listed), default=None),
        )


@dataclass
class Board:
    company: Company
    read_at: datetime | None = None  # the last read; None if never read
    roles: int | None = None
    for_you: int | None = None
    error: str | None = None
    failed_reads: int = 0  # in a row, up to the last read
    first_read_at: datetime | None = None
    sent: int = 0
    saved: JobFigures = field(default_factory=JobFigures)

    @property
    def state(self) -> State:
        if self.read_at is None:
            return "not read yet"
        if self.error:
            return "can't read"
        if not self.roles:
            return "no roles"
        if not self.for_you:
            return "nothing for you"
        return "ok"


@dataclass
class Source:
    name: str
    kind: SourceKind
    sent: int | None  # None where nothing is sent to the AI
    sent_since: datetime | None  # when the first of them was sent
    saved_from_sent: int  # jobs saved from the postings counted in `sent`
    saved: JobFigures


@dataclass
class Figures:
    boards: list[Board]
    sources: list[Source]


def figures(db: Session, user_id: int) -> Figures:
    companies = db.scalars(
        select(Company)
        .where(
            Company.user_id == user_id,
            Company.board_kind.is_not(None),
            Company.board_slug.is_not(None),
            Company.excluded.is_(False),
        )
        .order_by(func.lower(Company.name))
    ).all()
    boards = {c.id: Board(c) for c in companies}
    _add_reads(db, user_id, boards)

    sent = db.execute(
        select(
            SentPosting.link_key, SentPosting.source, SentPosting.company_id, SentPosting.sent_at
        )
        .where(SentPosting.user_id == user_id)
        .where(or_(SentPosting.source.is_not(None), SentPosting.company_id.is_not(None)))
    ).all()
    sent_from = {key: (_group(source, company), company) for key, source, company, _ in sent}
    sent_since: dict[str, datetime] = {}
    for key, *_, at in sent:
        group = sent_from[key][0]
        sent_since[group] = min(at, sent_since.get(group, at))
    jobs = db.scalars(select(Job).where(Job.user_id == user_id)).all()

    board_jobs: dict[int, list[Job]] = defaultdict(list)
    from_sent: Counter[str] = Counter()
    for job in jobs:
        # A job saved from a posting the scout listed keeps that posting's link as source_url.
        if not job.source_url or not (origin := sent_from.get(sent_key(job.source_url))):
            continue
        from_sent[origin[0]] += 1
        if origin[1] in boards:
            board_jobs[origin[1]].append(job)
    for company, count in Counter(c for _, c in sent_from.values() if c is not None).items():
        if company in boards:
            boards[company].sent = count
    for company, saved in board_jobs.items():
        boards[company].saved = JobFigures.of(saved)

    sent_counts = Counter(group for group, _ in sent_from.values())
    by_group: dict[str, list[Job]] = defaultdict(list)
    for job in jobs:
        by_group[_group(job.source, None)].append(job)
    sources = [
        Source(
            name=group,
            kind=_kind(group),
            sent=None if _kind(group) in ("ai", "you", "import") else sent_counts[group],
            sent_since=sent_since.get(group),
            saved_from_sent=from_sent[group],
            saved=JobFigures.of(by_group[group]),
        )
        for group in sorted(
            set(by_group) | set(sent_counts), key=lambda g: (-len(by_group[g]), g.lower())
        )
    ]
    return Figures(boards=list(boards.values()), sources=sources)


def _add_reads(db: Session, user_id: int, boards: dict[int, Board]) -> None:
    """The last read of each company's current board, when it was first read, and how many
    reads in a row have failed."""
    current = and_(
        Company.id == BoardRead.company_id,
        Company.board_kind == BoardRead.board_kind,
        Company.board_slug == BoardRead.board_slug,
    )
    latest = db.scalars(
        select(BoardRead)
        .join(Company, current)
        .where(BoardRead.user_id == user_id)
        .ext(distinct_on(BoardRead.company_id))
        .order_by(BoardRead.company_id, BoardRead.read_at.desc())
    )
    for read in latest:
        if board := boards.get(read.company_id):
            board.read_at, board.error = read.read_at, read.error
            board.roles, board.for_you = read.roles, read.for_you

    last_ok = (
        select(BoardRead.company_id, func.max(BoardRead.read_at).label("at"))
        .join(Company, current)
        .where(BoardRead.user_id == user_id, BoardRead.error.is_(None))
        .group_by(BoardRead.company_id)
        .subquery()
    )
    failed_since_ok = and_(
        BoardRead.error.is_not(None), or_(last_ok.c.at.is_(None), BoardRead.read_at > last_ok.c.at)
    )
    rows = db.execute(
        select(
            BoardRead.company_id,
            func.min(BoardRead.read_at),
            func.count().filter(failed_since_ok),
        )
        .join(Company, current)
        .outerjoin(last_ok, last_ok.c.company_id == BoardRead.company_id)
        .where(BoardRead.user_id == user_id)
        .group_by(BoardRead.company_id)
    )
    for company, first, failed in rows:
        if board := boards.get(company):
            board.first_read_at, board.failed_reads = first, failed


def _group(source: str | None, company_id: int | None) -> str:
    """The line of the "Where jobs come from" table that a job or sent posting counts for."""
    if company_id is not None or (source or "").endswith(" careers"):
        return BOARDS
    return AI_PROVIDERS.get(source or "", source or "Unknown")


def _kind(group: str) -> SourceKind:
    if group == BOARDS:
        return "boards"
    if group in AI_PROVIDERS.values():
        return "ai"
    return NOT_SENT.get(group, "feed")
