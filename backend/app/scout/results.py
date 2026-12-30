"""What the AI must return, and how it is saved."""

import json
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.facts import CONTRACT, stated
from app.identity import company_key
from app.jobs import add_event, find_job, new_job, record_check, record_score
from app.links import link_key
from app.models import Company, Job, Run, now
from app.pay import PayAnswer, save_answer, set_pay_text
from app.sources import Posting, posting_check, web_link
from app.sources.application_form import DETAIL, hiring_terms, read_form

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
    pay: PayAnswer
    contract_type: str | None = Field(description=CONTRACT)
    posted_on: str | None = Field(description="YYYY-MM-DD")
    evidence: str = Field(description="What you verified, and on which pages")
    matched_skills: list[str] = Field(description="The candidate's skills the role asks for")
    missing_requirements: list[str] = Field(
        description="What the role requires that the candidate's experience doesn't show"
    )
    seniority_fit: Literal["below", "matches", "above"] = Field(
        description="The role's level against the candidate's"
    )
    profile_fit_rationale: str
    profile_fit: int = Field(
        description="0 to 100: how well the candidate's experience and skills fit the role. "
        "Not pay, location or the company"
    )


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
# Kept with a new job, for tailoring a CV to it later.
POSTING_TEXT_LENGTH = 20_000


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
        if not web_link(found.url):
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
            record_check(job, recheck.status, "scout", recheck.evidence, run)
            if job.posting_status == "removed":
                run.jobs_removed += 1

    run.summary = data.get("summary")
    run.error = "\n".join(problems) or None


def _save_job(db: Session, run: Run, found: FoundJob, postings: list[Posting]) -> str | None:
    """Commits the job on its own, so that nobody adding the same one waits for the others, and a
    problem with a later one doesn't lose it. Returns why it was skipped, if it was."""
    job = find_job(db, run.user_id, found.company, found.title, found.url)
    if job and job.removed_by_user:
        return f"Skipped {found.company}: you marked this job removed"
    terms = hiring_terms(read_form(found.url))  # goes online, so before anything is written
    try:
        _write_job(db, run, found, postings, terms)
        db.commit()
    except IntegrityError:  # added by someone else since it was looked up, so update theirs
        db.rollback()
        _write_job(db, run, found, postings, terms)
        db.commit()
    return None


def _write_job(db: Session, run: Run, found: FoundJob, postings: list[Posting], terms: str) -> None:
    job = find_job(db, run.user_id, found.company, found.title, found.url)
    number = found.listed_posting
    listed = postings[number - 1] if number and 0 < number <= len(postings) else None
    if job:
        run.jobs_updated += 1
        if job.posting_status == "removed":  # advertised again, usually with a new link
            job.url, job.link_key = found.url, link_key(found.url)
        record_check(job, "open", "scout", run=run)
    else:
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
        add_event(job, "found", "scout", run=run)
        db.add(job)
        run.jobs_new += 1

    # Never replace a known fact with "unknown".
    facts = {
        "remote_rules": found.remote_rules,
        "contract_type": stated(found.contract_type)
        or ("freelance or contract" if listed and listed.contract else None),
        "posted_on": _date(found.posted_on),
    }
    for field, value in facts.items():
        if value:
            setattr(job, field, value)
    save_answer(job, found.pay)
    if found.pay.is_empty() and job.pay_minimum is None and listed and listed.salary:
        set_pay_text(job, listed.salary)  # the feed's or board's own figures
    if listed and listed.description and not job.posting_pasted_at:
        job.posting_text = listed.description[:POSTING_TEXT_LENGTH]
    judged = {
        "Matched skills": ", ".join(found.matched_skills) or "None named",
        "Missing": ", ".join(found.missing_requirements) or "Nothing named",
        "Seniority": {"below": "Below yours", "matches": "Matches yours", "above": "Above yours"}[
            found.seniority_fit
        ],
    }
    job.details = {**job.details, "Evidence": found.evidence, **judged}
    if terms:
        job.details = {**job.details, DETAIL: terms}
    record_score(job, found.profile_fit, found.profile_fit_rationale, "scout", run, judged)
