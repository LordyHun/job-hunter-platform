from datetime import datetime
from typing import Literal

from croniter import croniter
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.auth import CurrentUser, Db, get_owned
from app.models import Job, JobEvent, Prompt, Run, Schedule
from app.scout.schedule import ACTIVE, ONE_JOB, POSTING_CHECK, new_run, next_run

router = APIRouter()


class RunIn(BaseModel):
    prompt_id: int
    provider: Literal["claude", "codex"]
    model: str | None = None

    @field_validator("model")
    @classmethod
    def plain_model_name(cls, value: str | None) -> str | None:
        # The name becomes a command-line argument, so it must not look like a flag.
        if value and value.startswith("-"):
            raise ValueError("Not a model name")
        return value or None


class ScheduleIn(RunIn):
    cron: str
    enabled: bool = True

    @field_validator("cron")
    @classmethod
    def valid_cron(cls, value: str) -> str:
        if len(value.split()) != 5 or not croniter.is_valid(value):
            raise ValueError("Use five cron fields, like 17 8 * * * for every day at 08:17")
        return value


class ScheduleOut(ScheduleIn):
    model_config = ConfigDict(from_attributes=True)

    id: int
    next_run_at: datetime | None


class RunSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    schedule_id: int | None
    prompt_id: int | None
    provider: str
    model: str | None
    trigger: str
    status: str
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    summary: str | None
    error: str | None
    jobs_new: int
    jobs_updated: int
    jobs_removed: int
    usage_before: dict | None
    usage_after: dict | None
    job_id: int | None
    company_id: int | None


class RunChange(BaseModel):
    """A job this run found, removed, reopened or updated, from the job's timeline."""

    job_id: int
    company: str
    title: str
    type: str
    note: str | None


class RunDetail(RunSummary):
    prompt_text: str | None
    raw_output: str | None
    changes: list[RunChange] = []


@router.get("/schedules")
def list_schedules(user: CurrentUser, db: Db) -> list[ScheduleOut]:
    rows = db.scalars(select(Schedule).where(Schedule.user_id == user.id).order_by(Schedule.id))
    return [ScheduleOut.model_validate(s) for s in rows]


@router.post("/schedules", status_code=201)
def create_schedule(body: ScheduleIn, user: CurrentUser, db: Db) -> ScheduleOut:
    get_owned(db, Prompt, body.prompt_id, user)
    schedule = Schedule(
        user_id=user.id, next_run_at=next_run(body.cron, user.timezone), **body.model_dump()
    )
    db.add(schedule)
    db.commit()
    return ScheduleOut.model_validate(schedule)


@router.put("/schedules/{id}")
def update_schedule(id: int, body: ScheduleIn, user: CurrentUser, db: Db) -> ScheduleOut:
    schedule = get_owned(db, Schedule, id, user)
    get_owned(db, Prompt, body.prompt_id, user)
    for field, value in body.model_dump().items():
        setattr(schedule, field, value)
    schedule.next_run_at = next_run(schedule.cron, user.timezone)
    db.commit()
    return ScheduleOut.model_validate(schedule)


@router.delete("/schedules/{id}", status_code=204)
def delete_schedule(id: int, user: CurrentUser, db: Db) -> None:
    db.delete(get_owned(db, Schedule, id, user))
    db.commit()


@router.post("/schedules/{id}/run", status_code=201)
def run_now(id: int, user: CurrentUser, db: Db) -> RunSummary:
    run = new_run(get_owned(db, Schedule, id, user), "manual")
    db.add(run)
    try:
        db.commit()
    except IntegrityError as e:
        raise HTTPException(409, "This schedule is already queued or running") from e
    return RunSummary.model_validate(run)


@router.get("/runs")
def list_runs(user: CurrentUser, db: Db) -> list[RunSummary]:
    runs = db.scalars(select(Run).where(Run.user_id == user.id).order_by(Run.id.desc()).limit(100))
    return [RunSummary.model_validate(r) for r in runs]


@router.post("/runs", status_code=201)
def run_prompt(body: RunIn, user: CurrentUser, db: Db) -> RunSummary:
    """Runs a prompt once, without a schedule."""
    get_owned(db, Prompt, body.prompt_id, user)
    active = select(Run.id).where(
        Run.prompt_id == body.prompt_id, Run.status.in_(ACTIVE), Run.trigger.not_in(ONE_JOB)
    )
    if db.scalar(active):
        raise HTTPException(409, "This prompt is already queued or running")
    run = Run(user_id=user.id, trigger="manual", **body.model_dump())
    db.add(run)
    db.commit()
    return RunSummary.model_validate(run)


@router.post("/posting-checks", status_code=201)
def check_postings(user: CurrentUser, db: Db) -> RunSummary:
    """Checks whether saved jobs are still open, without AI."""
    if db.scalar(select(Run.id).where(Run.user_id == user.id, Run.status.in_(ACTIVE))):
        raise HTTPException(409, "Wait for the current run, which checks your jobs too")
    run = Run(user_id=user.id, provider=POSTING_CHECK, trigger="manual")
    db.add(run)
    db.commit()
    return RunSummary.model_validate(run)


@router.get("/runs/{id}")
def get_run(id: int, user: CurrentUser, db: Db) -> RunDetail:
    run = get_owned(db, Run, id, user)
    rows = db.execute(
        select(JobEvent.job_id, Job.company, Job.title, JobEvent.type, JobEvent.note)
        .join(Job, Job.id == JobEvent.job_id)
        .where(JobEvent.run_id == run.id, Job.user_id == user.id)
        .order_by(JobEvent.type, Job.company, Job.title)
    )
    changes = [RunChange(**row._mapping) for row in rows]
    return RunDetail.model_validate(run).model_copy(update={"changes": changes})
