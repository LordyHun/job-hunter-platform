"""What the AI must return, and how it is saved."""

import json
from datetime import date
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.identity import company_key
from app.jobs import add_event, find_job, new_job, record_check
from app.links import link_key
from app.models import Company, Job, Run, now
from app.sources import Posting, posting_check

# OpenAI's strict mode needs every field to be required, so there are no defaults here:
# facts that may be unknown are "or null" instead. It also writes fields in this order,
# so the evidence comes before the score.


class FoundJob(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company: str
    title: str
    url: str = Field(description="The employer's own page for this posting")
    listed_posting: int | None = Field(description="Its number in new_postings, else null")
    remote_rules: str | None = Field(description="Where the employee may work from")
    compensation: str | None = Field(description="Published pay for this role. Null if unknown")
    contract_type: str | None
    posted_on: str | None = Field(description="YYYY-MM-DD")
    evidence: str = Field(description="What you verified, and on which pages")
    fit_rationale: str
    fit_score: int = Field(description="0 to 100")


class Recheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: int
    evidence: str
    status: Literal["open", "removed", "unclear"]


class ScoutResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(description="One or two sentences on what was searched and found")
    jobs: list[FoundJob]
    rechecks: list[Recheck]


SCHEMA = json.dumps(ScoutResult.model_json_schema())


def _valid(model: type[BaseModel], items: list, problems: list[str]) -> list:
    """Validate one by one, so a single bad item doesn't lose the rest."""
    good = []
    for item in items:
        try:
            good.append(model.model_validate(item))
        except ValidationError as e:
            problems.append(f"Skipped an invalid {model.__name__}: {e.errors()[0]['msg']}")
    return good


def _date(value: str | None) -> date | None:
    try:
        return date.fromisoformat(value or "")
    except ValueError:
        return None


def save_results(
    db: Session, run: Run, answer: str, postings: list[Posting], rechecked: list[Job]
) -> None:
    data = json.loads(answer)
    problems: list[str] = []
    excluded = set(
        db.scalars(select(Company.name_key).where(Company.user_id == run.user_id, Company.excluded))
    )

    boards: dict = {}
    for found in _valid(FoundJob, data.get("jobs", []), problems):
        link = urlsplit(found.url)
        if link.scheme not in ("http", "https") or not link.hostname:
            problems.append(f"Skipped {found.company}: not a web link")
        elif company_key(found.company) in excluded:
            problems.append(f"Skipped {found.company}: excluded company")
        elif posting_check.check_posting(found.url, boards) == "removed":
            problems.append(f"Skipped {found.company}: the posting is gone")
        elif problem := _save_job(db, run, found, postings):
            problems.append(problem)

    by_id = {job.id: job for job in rechecked}
    for recheck in _valid(Recheck, data.get("rechecks", []), problems):
        # Each job counts once, so a repeated answer can't pass for a second check.
        if job := by_id.pop(recheck.job_id, None):
            record_check(job, recheck.status, "scout", recheck.evidence)
            if job.posting_status == "removed":
                run.jobs_removed += 1

    run.summary = data.get("summary")
    run.error = "\n".join(problems) or None


def _save_job(db: Session, run: Run, found: FoundJob, postings: list[Posting]) -> str | None:
    """Returns why the job was skipped, if it was."""
    job = find_job(db, run.user_id, found.company, found.title, found.url)
    if job and job.removed_by_user:
        return f"Skipped {found.company}: you marked this job removed"
    if job:
        run.jobs_updated += 1
        if job.posting_status == "removed":  # advertised again, usually with a new link
            job.url, job.link_key = found.url, link_key(found.url)
        record_check(job, "open", "scout")
    else:
        number = found.listed_posting
        listed = postings[number - 1] if number and 0 < number <= len(postings) else None
        job = new_job(
            run.user_id,
            found.company,
            found.title,
            found.url,
            source=listed.source if listed else run.provider,
            source_url=listed.url if listed else None,
            details={},
            last_checked_at=now(),
        )
        add_event(job, "found", "scout")
        db.add(job)
        run.jobs_new += 1

    # Never replace a known fact with "unknown".
    facts = {
        "remote_rules": found.remote_rules,
        "compensation": found.compensation,
        "contract_type": found.contract_type,
        "posted_on": _date(found.posted_on),
    }
    for field, value in facts.items():
        if value:
            setattr(job, field, value)
    job.fit_score = min(max(found.fit_score, 0), 100)
    job.fit_rationale = found.fit_rationale
    job.details = {**job.details, "Evidence": found.evidence}
    db.flush()  # so a duplicate later in the same answer finds this job
    return None
