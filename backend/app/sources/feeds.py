"""Sites that list remote roles. Their terms ask for a link back, so `url` is their own page."""

import logging
import time
from collections.abc import Callable
from urllib.parse import quote

from app.sources import Posting, get_jobs, pay_range, plain_text, to_datetime, web_link

log = logging.getLogger(__name__)

SIX_HOURS = 6 * 60 * 60
# The last answer from each address, and when it was asked for.
_answers: dict[str, tuple[float, list[Posting]]] = {}


def _remoteok(job: dict) -> Posting:
    return Posting(
        source="RemoteOK",
        company=plain_text(job["company"]),
        title=plain_text(job["position"]),
        url=job["url"],
        location=plain_text(job.get("location")),
        salary=pay_range(job.get("salary_min"), job.get("salary_max"), "USD"),
        description=plain_text(job.get("description")),
        published_at=to_datetime(job.get("date")),
    )


def _remotive(job: dict) -> Posting:
    return Posting(
        source="Remotive",
        company=plain_text(job["company_name"]),
        title=plain_text(job["title"]),
        url=job["url"],
        location=plain_text(job.get("candidate_required_location")),
        salary=plain_text(job.get("salary")),
        description=plain_text(job.get("description")),
        published_at=to_datetime(job.get("publication_date")),
    )


def _himalayas(job: dict) -> Posting:
    return Posting(
        source="Himalayas",
        company=plain_text(job["companyName"]),
        title=plain_text(job["title"]),
        url=job["guid"],
        location=", ".join(job.get("locationRestrictions") or ["Worldwide"]),
        salary=pay_range(
            job.get("minSalary"), job.get("maxSalary"), job.get("currency"), job.get("salaryPeriod")
        ),
        description=plain_text(job.get("description")),
        published_at=to_datetime(job.get("pubDate")),
    )


def _jobicy(job: dict) -> Posting:
    return Posting(
        source="Jobicy",
        company=plain_text(job["companyName"]),
        title=plain_text(job["jobTitle"]),
        url=job["url"],
        location=plain_text(job.get("jobGeo")),
        salary=pay_range(
            job.get("salaryMin"),
            job.get("salaryMax"),
            job.get("salaryCurrency"),
            job.get("salaryPeriod"),
        ),
        description=plain_text(job.get("jobDescription")),
        published_at=to_datetime(job.get("pubDate")),
    )


# A keyword goes in {}. RemoteOK only searches tags, and found none for "machine learning", so its
# newest jobs are read too. Remotive can search, but allows two requests a minute and asks for at
# most four a day, so one request for all its jobs is better.
FEEDS = [
    ("https://remoteok.com/api", _remoteok),
    ("https://remoteok.com/api?tags={}", _remoteok),
    ("https://remotive.com/api/remote-jobs", _remotive),
    ("https://himalayas.app/jobs/api/search?sort=recent&q={}", _himalayas),
    ("https://jobicy.com/api/jobs?count=100&tag={}", _jobicy),
]


def read_feeds(keywords: list[str]) -> list[Posting]:
    found = {}
    for address, read in FEEDS:
        for keyword in keywords[:3] if "{}" in address else [""]:
            for posting in _read(address.format(quote(keyword, safe="")), read):
                found[posting.url] = posting  # several keywords can find the same job
    return list(found.values())


def _read(address: str, read: Callable[[dict], Posting]) -> list[Posting]:
    asked_at, postings = _answers.get(address, (-SIX_HOURS, []))
    if time.monotonic() - asked_at < SIX_HOURS:
        return postings
    postings = []
    _answers[address] = (time.monotonic(), postings)  # first, so a failure also waits six hours
    try:
        jobs = list(get_jobs(address))
    except Exception as e:  # whatever went wrong, the other feeds still count
        log.warning("Could not read %s: %r", address, e)
        return postings
    for job in jobs:
        try:
            posting = read(job)
        except Exception as e:  # RemoteOK's first entry is always its terms, not a job
            log.debug("Skipped an entry of %s: %r", address, e)
            continue
        if posting.company and posting.title and web_link(posting.url):
            postings.append(posting)
    return postings
