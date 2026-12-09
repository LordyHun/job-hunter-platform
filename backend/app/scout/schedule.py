from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from croniter import croniter

from app.models import Run, Schedule, now

ACTIVE = ("queued", "running")
POSTING_CHECK = "posting check"  # the provider of runs that only check postings, without AI
TAILOR = "tailor"  # the trigger of runs that pick a CV's items for a job
READ = "read"  # the trigger of runs that read one job's posting and score it
# The provider and trigger of runs that read a company's website for its logo, without AI.
WEBSITE = "website"
# Runs for one job, which never search, even when they use a prompt's criteria.
ONE_JOB = (TAILOR, READ)


def next_run(cron: str, timezone: str, after: datetime | None = None) -> datetime:
    local = (after or now()).astimezone(ZoneInfo(timezone))
    return croniter(cron, local).get_next(datetime).astimezone(UTC)


def new_run(schedule: Schedule, trigger: str) -> Run:
    return Run(
        user_id=schedule.user_id,
        schedule_id=schedule.id,
        prompt_id=schedule.prompt_id,
        provider=schedule.provider,
        model=schedule.model,
        trigger=trigger,
    )
