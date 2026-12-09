"""Sites that list jobs. Their terms ask for a link back, so `url` is their own page."""

import logging
import time
from collections.abc import Callable
from urllib.parse import quote

from app.sources import (
    Posting,
    get_items,
    get_jobs,
    get_json,
    pay_range,
    plain_text,
    to_datetime,
    web_link,
)
from app.sources.projects import (
    FREELANCERMAP_SEARCH,
    GULP_SEARCH,
    freelancermap_project,
    freelancermap_projects,
    gulp_project,
    gulp_projects,
)

log = logging.getLogger(__name__)

SIX_HOURS = 6 * 60 * 60
# The last answer from each address, and when it was asked for.
_answers: dict[str, tuple[float, list[Posting]]] = {}


def _remoteok(job: dict) -> Posting:
    return Posting(
        source="RemoteOK",
        remote=True,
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
        remote=True,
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
        remote=True,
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
        remote=True,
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


def _we_work_remotely(item: dict) -> Posting:
    company, _, title = item["title"].partition(": ")  # as in "Acme: Senior Engineer"
    return Posting(
        source="We Work Remotely",
        remote=True,
        company=plain_text(company),
        title=plain_text(title),
        url=item["link"],
        location=plain_text(item.get("region")),
        description=plain_text(item.get("description")),
        published_at=to_datetime(item.get("pubDate")),
    )


def _working_nomads(job: dict) -> Posting:
    return Posting(
        source="Working Nomads",
        remote=True,
        company=plain_text(job["company_name"]),
        title=plain_text(job["title"]),
        url=job["url"],
        location=plain_text(job.get("location")),
        description=plain_text(job.get("description")),
        published_at=to_datetime(job.get("pub_date")),
    )


def _hacker_news(comment: dict) -> Posting:
    # Most ads start "Acme | Senior Engineer | Remote (EU) | Full-time". Others are skipped.
    text = comment["comment_text"]
    company, title, *details = plain_text(text.split("<p>", 1)[0]).split("|")
    return Posting(
        source="Hacker News",
        company=company.strip(),
        title=title.strip(),
        url=f"https://news.ycombinator.com/item?id={int(comment['objectID'])}",
        location=details[0].strip() if details else "",
        description=plain_text(text),
        published_at=to_datetime(comment.get("created_at")),
    )


HN_SEARCH = "https://hn.algolia.com/api/v1/search_by_date"


def _hiring_thread(address: str) -> list:
    """The job ads in the newest monthly "Ask HN: Who is hiring?" thread: its top-level comments."""
    threads = get_json(address)["hits"]
    story = next((t["objectID"] for t in threads if "who is hiring" in t["title"].lower()), None)
    if story is None:
        raise ValueError("No hiring thread found")
    comments = get_json(f"{HN_SEARCH}?tags=comment,story_{int(story)}&hitsPerPage=1000")["hits"]
    return [c for c in comments if str(c.get("parent_id")) == str(story)]


def _rss(address: str) -> list:
    return get_items(address, "item")


# A keyword goes in {}. RemoteOK only searches tags, and found none for "machine learning", so its
# newest jobs are read too. Remotive can search, but allows two requests a minute and asks for at
# most four a day, so one request for all its jobs is better. Left out: We Work Remotely's
# full-stack feed, which lists hundreds of big companies' jobs of every kind, and the Python.org
# job board, whose feed has no dates, so its postings would be sent to the AI on every run.
# freelancermap and GULP list freelance and contract projects, many through brokers.
FEEDS: list[tuple[str, Callable[[dict], Posting], Callable[[str], list]]] = [
    ("https://remoteok.com/api", _remoteok, get_jobs),
    ("https://remoteok.com/api?tags={}", _remoteok, get_jobs),
    ("https://remotive.com/api/remote-jobs", _remotive, get_jobs),
    ("https://himalayas.app/jobs/api/search?sort=recent&q={}", _himalayas, get_jobs),
    ("https://jobicy.com/api/jobs?count=100&tag={}", _jobicy, get_jobs),
    (
        "https://weworkremotely.com/categories/remote-back-end-programming-jobs.rss",
        _we_work_remotely,
        _rss,
    ),
    ("https://www.workingnomads.com/api/exposed_jobs/", _working_nomads, get_jobs),
    (f"{HN_SEARCH}?tags=story,author_whoishiring&hitsPerPage=5", _hacker_news, _hiring_thread),
    (FREELANCERMAP_SEARCH, freelancermap_project, freelancermap_projects),
    (GULP_SEARCH, gulp_project, gulp_projects),
]


def read_feeds(keywords: list[str]) -> list[Posting]:
    found = {}
    for address, read, fetch in FEEDS:
        for keyword in keywords[:3] if "{}" in address else [""]:
            for posting in _read(address.format(quote(keyword, safe="")), read, fetch):
                found[posting.url] = posting  # several keywords can find the same job
    return list(found.values())


def _read(
    address: str, read: Callable[[dict], Posting], fetch: Callable[[str], list]
) -> list[Posting]:
    asked_at, postings = _answers.get(address, (-SIX_HOURS, []))
    if time.monotonic() - asked_at < SIX_HOURS:
        return postings
    postings = []
    _answers[address] = (time.monotonic(), postings)  # first, so a failure also waits six hours
    try:
        jobs = list(fetch(address))
    except Exception as e:  # whatever went wrong, the other feeds still count
        log.warning("Could not read %s: %r", address, e)
        return postings
    for job in jobs:
        try:
            posting = read(job)
        except Exception as e:  # such as RemoteOK's first entry, which is always its terms
            log.debug("Skipped an entry of %s: %r", address, e)
            continue
        if posting.company and posting.title and web_link(posting.url):
            postings.append(posting)
    return postings
