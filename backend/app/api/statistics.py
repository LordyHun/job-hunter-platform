"""The Statistics page: how each watched careers board does, and where jobs come from."""

from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel

from app import board_stats
from app.auth import CurrentUser, Db
from app.board_stats import SourceKind, State
from app.sources.career_boards import board_link

router = APIRouter(prefix="/statistics")


class Saved(BaseModel):
    """Jobs saved from a board or source."""

    jobs: int
    open: int  # postings not removed
    applied: int  # any status past New and Interested
    best_fit: int | None
    median_fit: float | None
    last_found_at: datetime | None


class BoardStats(BaseModel):
    key: str  # the company's page is /companies/<key>
    company: str
    board_kind: str
    board_url: str
    state: State
    read_at: datetime | None  # the last read, by a scout run
    roles: int | None  # listed at the last read
    for_you: int | None  # of those, naming a feed keyword and open to where you live
    error: str | None
    failed_reads: int  # in a row, up to the last read
    first_read_at: datetime | None
    sent: int  # postings sent to the AI, all time
    saved: Saved


class SourceStats(BaseModel):
    name: str
    kind: SourceKind
    sent: int | None  # None where nothing is sent to the AI
    sent_since: datetime | None
    saved_from_sent: int
    saved: Saved


class BoardTotals(BaseModel):
    boards: int
    states: dict[State, int]
    roles: int
    for_you: int
    sent: int
    jobs: int
    applied: int
    best_fit: int | None
    last_read_at: datetime | None


class Statistics(BaseModel):
    totals: BoardTotals
    boards: list[BoardStats]
    sources: list[SourceStats]


@router.get("")
def statistics(user: CurrentUser, db: Db) -> Statistics:
    figures = board_stats.figures(db, user.id)
    boards = [
        BoardStats(
            key=b.company.name_key,
            company=b.company.name,
            board_kind=b.company.board_kind or "",
            board_url=board_link(b.company.board_kind or "", b.company.board_slug or ""),
            state=b.state,
            read_at=b.read_at,
            roles=b.roles,
            for_you=b.for_you,
            error=b.error,
            failed_reads=b.failed_reads,
            first_read_at=b.first_read_at,
            sent=b.sent,
            saved=Saved(**vars(b.saved)),
        )
        for b in figures.boards
    ]
    states: dict[State, int] = {}
    for b in boards:
        states[b.state] = states.get(b.state, 0) + 1
    totals = BoardTotals(
        boards=len(boards),
        states=states,
        roles=sum(b.roles or 0 for b in boards),
        for_you=sum(b.for_you or 0 for b in boards),
        sent=sum(b.sent for b in boards),
        jobs=sum(b.saved.jobs for b in boards),
        applied=sum(b.saved.applied for b in boards),
        best_fit=max(
            (b.saved.best_fit for b in boards if b.saved.best_fit is not None), default=None
        ),
        last_read_at=max((b.read_at for b in boards if b.read_at), default=None),
    )
    sources = [
        SourceStats(
            name=s.name,
            kind=s.kind,
            sent=s.sent,
            sent_since=s.sent_since,
            saved_from_sent=s.saved_from_sent,
            saved=Saved(**vars(s.saved)),
        )
        for s in figures.sources
    ]
    return Statistics(totals=totals, boards=boards, sources=sources)
