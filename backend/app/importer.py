"""One-off import of the old Excel tracker and prompt."""

import re
from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.identity import company_key, title_key
from app.jobs import add_event, find_job, new_job, record_score
from app.links import link_key
from app.models import Company, Prompt, User
from app.pay import set_pay_text
from app.sources.career_boards import board_from_url

# The first match wins, so "Rejected before interview" is a rejection.
STATUS_WORDS = [
    ("reject", "rejected"), ("ghost", "ghosted"), ("withdr", "withdrawn"),
    ("not proceeding", "not_proceeding"), ("dead lead", "not_proceeding"),
    ("closed before", "not_proceeding"), ("not applied", "new"), ("offer", "offer"),
    ("interview", "interviewing"), ("screening", "screening"), ("applied", "applied"),
    ("interested", "interested"),
]  # fmt: skip
EXCLUDE = re.compile(r"\bexclude|do not (reintroduce|resurface)", re.IGNORECASE)
ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
# Columns with a place of their own. The rest are kept in the job's details.
MAPPED = {
    "Job Key", "Company", "Title", "Original Application URL", "Location / Remote Rules",
    "Contract Type", "Published Compensation", "Posting Date", "First Found Date", "Fit Score",
    "Fit Rationale", "Application Status", "Applied Date", "Outcome", "Follow-up Date",
    "Posting Status", "Last Checked Date", "User Notes",
}  # fmt: skip
# Profile rows about the workbook rather than the candidate.
WORKBOOK_FIELDS = {
    "Field", "Deduplication", "Application status values", "Posting status values",
    "Tracker provenance",
}  # fmt: skip


def to_date(value: object) -> date | None:
    """Excel dates arrive as dates, day numbers, or text that starts with a date."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, int | float):
        return date(1899, 12, 30) + timedelta(days=int(value))
    found = ISO_DATE.match(str(value or ""))
    return date.fromisoformat(found[0]) if found else None


def to_status(value: object) -> str:
    text = str(value or "").lower()
    return next((status for word, status in STATUS_WORDS if word in text), "new")


def noon(day: date) -> datetime:
    return datetime.combine(day, time(12), UTC)


def same_job(a: dict, b: dict) -> bool:
    if company_key(a["Company"]) != company_key(b["Company"]):
        return False
    link = link_key(a["Original Application URL"])
    return title_key(a["Title"]) == title_key(b["Title"]) or (
        link is not None and link == link_key(b["Original Application URL"])
    )


def merge(rows: list[dict]) -> dict:
    """One job from its duplicate rows: a row with a real status wins over "New"."""
    rows = sorted(rows, key=lambda r: to_status(r["Application Status"]) == "new")
    merged = {k: next((r[k] for r in rows if r[k] not in (None, "")), None) for k in rows[0]}
    if len({r["Original Application URL"] for r in rows}) > 1:
        merged["Original Application URL"] = None  # copied from another job at some point
    return merged


def import_tracker(db: Session, user: User, path: Path) -> Iterable[str]:
    """Yields a line for everything worth reviewing. Safe to run again."""
    workbook = load_workbook(path, read_only=True, data_only=True)
    if not user.preferences:
        user.preferences = "\n".join(
            f"{field}: {value}"
            for field, value, *_ in workbook["Profile"].iter_rows(values_only=True)
            if field and value and field not in WORKBOOK_FIELDS
        )
        yield "Preferences imported"

    header, *cells = workbook["Jobs"].iter_rows(values_only=True)
    rows: list[dict] = [dict(zip(header, row, strict=False)) for row in cells if any(row)]
    groups: list[list[dict]] = []
    for row in rows:
        if not row["Company"] or not row["Title"]:
            yield f"Skipped a row with no company or title: {row['Original Application URL']}"
            continue
        group = next((g for g in groups if any(same_job(row, r) for r in g)), None)
        if group:
            group.append(row)
        else:
            groups.append([row])

    added = 0
    for group in groups:
        row = merge(group)
        name = f"{row['Company']}: {row['Title']}"
        if len({r["Original Application URL"] for r in group}) > 1:
            yield f"Link dropped, its rows disagree: {name}"
        if len({to_status(r["Application Status"]) for r in group}) > 1:
            yield f"Statuses disagree, kept '{to_status(row['Application Status'])}': {name}"
        if not find_job(db, user.id, row["Company"], row["Title"], row["Original Application URL"]):
            db.add(job_from_row(user, row))
            db.flush()
            added += 1
    yield f"{added} jobs added from {len(rows)} rows ({len(groups)} different jobs)"
    yield from import_companies(db, user, groups)
    db.commit()


def job_from_row(user: User, row: dict):
    checked = to_date(row["Last Checked Date"])
    applied = to_date(row["Applied Date"])
    earliest = min(filter(None, [applied, checked]), default=datetime.now(UTC).date())
    found = to_date(row["First Found Date"]) or earliest
    posting = str(row["Posting Status"] or "").lower()
    removed = posting.startswith(("closed", "removed"))
    job = new_job(
        user.id,
        row["Company"],
        row["Title"],
        row["Original Application URL"],
        source="Old tracker",
        remote_rules=row["Location / Remote Rules"],
        contract_type=row["Contract Type"],
        posted_on=to_date(row["Posting Date"]),
        posting_status="removed" if removed else "open" if posting[:4] == "open" else "unverified",
        last_checked_at=noon(checked) if checked else None,
        follow_up_on=to_date(row["Follow-up Date"]),
        notes=row["User Notes"] or "",
        created_at=noon(found),
        details={k: str(v) for k, v in row.items() if k and k not in MAPPED and v is not None},
    )
    set_pay_text(job, str(row["Published Compensation"] or ""))
    if row["Fit Score"] is not None:
        record_score(
            job, int(row["Fit Score"]), row["Fit Rationale"], "import", scored_at=noon(found)
        )
    add_event(job, "found", "import", noon(found))
    if removed:
        add_event(job, "posting_removed", "import", noon(checked or found), row["Posting Status"])

    status = to_status(row["Application Status"])
    if applied:
        add_event(job, "applied", "import", noon(applied))
    if status != "new" and not (status == "applied" and applied):
        outcome = str(row["Outcome"] or "")
        dates = [date.fromisoformat(d) for d in ISO_DATE.findall(outcome)]
        day = max(filter(None, [applied, dates[-1] if dates else checked or found]))
        add_event(job, status, "import", noon(day), outcome or str(row["Application Status"]))
    return job


def import_companies(db: Session, user: User, groups: list[list[dict]]) -> Iterable[str]:
    known = set(db.scalars(select(Company.name_key).where(Company.user_id == user.id)))
    companies: dict[str, Company] = {}
    for group in groups:
        row = merge(group)
        key = company_key(row["Company"])
        notes = [str(r[c] or "") for r in group for c in ("Application Priority", "User Notes")]
        reason = next((n for n in notes if EXCLUDE.search(n)), None)
        board = board_from_url(row["Original Application URL"])
        if key in known or not (reason or board):
            continue
        company = companies.setdefault(
            key, Company(user_id=user.id, name=row["Company"], name_key=key, excluded=False)
        )
        if board:
            company.board_kind, company.board_slug = board
        if reason:
            company.excluded, company.excluded_reason = True, reason
    db.add_all(companies.values())
    for company in companies.values():
        if company.excluded:
            yield f"Excluded, please review: {company.name} ({company.excluded_reason})"
    watched = [c.name for c in companies.values() if not c.excluded]
    yield f"Watching {len(watched)} career boards: {', '.join(watched)}"


def import_prompt(db: Session, user: User, path: Path, feed_keywords: str) -> str:
    """Keeps the search criteria. The app itself now does the workbook's bookkeeping."""
    name = "Imported scout prompt"
    if db.scalar(select(Prompt.id).where(Prompt.user_id == user.id, Prompt.name == name)):
        return f"Prompt already imported as '{name}'"
    text = path.read_text()
    first_heading = re.search(r"^[A-Z][A-Z ,]+\b.*:$", text, re.MULTILINE)
    start = first_heading.start() if first_heading else 0
    body = text[start:].split("\nTRACKER INTEGRITY:")[0].strip()
    db.add(Prompt(user_id=user.id, name=name, body=body, feed_keywords=feed_keywords))
    db.commit()
    return f"Prompt imported as '{name}'. Please read it through once."
