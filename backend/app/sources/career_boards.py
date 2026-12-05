"""Companies' own career boards: what their links mean, and the roles they list."""

import re
from urllib.parse import parse_qsl, quote, unquote

import httpx

from app.sources import Posting, get_jobs, pay_range, plain_text, to_datetime, web_link

UUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
# Each finds the company, then the posting's id if there is one.
LINKS = {
    "ashby": rf"jobs\.ashbyhq\.com/([^/]+)(?:/({UUID})(?![^/]))?",
    "greenhouse": r"(?:job-)?boards(?:\.eu)?\.greenhouse\.io/([^/]+)(?:/jobs/(\d+)(?![^/]))?",
    "lever": rf"jobs(?:\.eu)?\.lever\.co/([^/]+)(?:/({UUID})(?![^/]))?",
    # Short links, /j/<id>, don't say which company they belong to.
    "workable": r"apply\.workable\.com/(?!(?:api|j)(?:/|$))([^/]+)(?:/j/(\w+)(?![^/]))?",
}
APIS = {
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{}?includeCompensation=true",
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{}/jobs"
    "?content=true&pay_transparency=true",
    "lever": "https://api.lever.co/v0/postings/{}?mode=json",
    "workable": "https://apply.workable.com/api/v1/widget/accounts/{}?details=true",
}


def _read_link(url: str | None) -> tuple[str, str, str | None] | None:
    if not (link := web_link(url)):
        return None
    for kind, pattern in LINKS.items():
        if found := re.match(pattern, f"{link.hostname}{link.path}", re.IGNORECASE):
            slug, posting_id = found.groups()
            if slug == "embed":  # a Greenhouse board shown inside the company's own site
                query = dict(parse_qsl(link.query))
                slug, posting_id = query.get("for"), query.get("token")
            return (kind, unquote(slug), posting_id) if slug else None
    return None


def board_from_url(url: str | None) -> tuple[str, str] | None:
    """The kind of board and the company's name on it."""
    found = _read_link(url)
    return found[:2] if found else None


def posting_from_url(url: str | None) -> tuple[str, str, str] | None:
    """The same, plus the posting's id. None if the link is only to the board."""
    if not (found := _read_link(url)):
        return None
    kind, slug, posting_id = found
    return (kind, slug, posting_id) if posting_id else None


def read_board(kind: str, slug: str, company: str = "") -> list[Posting]:
    """Every open role. Raises httpx.HTTPError, KeyError or ValueError if it can't be read."""
    company = company or slug
    try:
        return [
            Posting(source=f"{company} careers", company=company, **READERS[kind](job, slug))
            for job in _board_jobs(kind, quote(slug, safe=""))
        ]
    except (AttributeError, TypeError) as e:
        raise ValueError(f"Unexpected answer from {kind}") from e


def _board_jobs(kind: str, slug: str) -> list:
    address = APIS[kind].format(slug)
    try:
        return get_jobs(address)
    except httpx.HTTPStatusError as e:
        if kind != "lever" or e.response.status_code != 404:
            raise
        return get_jobs(address.replace("api.lever.co", "api.eu.lever.co"))


def _places(places: list, remote: bool) -> str:
    return "; ".join(dict.fromkeys(filter(None, [*places, "Remote" if remote else ""])))


def _ashby(job: dict, slug: str) -> dict:
    pay = job.get("compensation") if job.get("shouldDisplayCompensationOnJobPostings", True) else {}
    places = [p.get("location") for p in [job, *(job.get("secondaryLocations") or [])]]
    return {
        "title": plain_text(job["title"]),
        "url": job["jobUrl"],
        "board_id": job["id"],
        # Its isRemote is also true for hybrid roles.
        "location": _places(places, job.get("workplaceType") == "Remote"),
        "salary": (pay or {}).get("scrapeableCompensationSalarySummary") or "",
        "description": plain_text(job.get("descriptionHtml")),
        "published_at": to_datetime(job.get("publishedAt")),
    }


def _greenhouse(job: dict, slug: str) -> dict:
    pay = [
        pay_range(
            (p.get("min_cents") or 0) / 100,
            (p.get("max_cents") or 0) / 100,
            p.get("currency_type"),
            p.get("title"),
        )
        for p in job.get("pay_input_ranges") or []
    ]
    return {
        "title": plain_text(job["title"]),
        "url": job["absolute_url"],
        "board_id": str(job["id"]),
        "location": (job.get("location") or {}).get("name") or "",
        "salary": "; ".join(pay),
        "description": plain_text(job.get("content")),
        "published_at": to_datetime(job.get("first_published")),
    }


def _lever(job: dict, slug: str) -> dict:
    place = job.get("categories") or {}
    pay = job.get("salaryRange") or {}
    sections = [f"<p>{s['text']}</p>{s['content']}" for s in job.get("lists") or []]
    return {
        "title": plain_text(job["text"]),
        "url": job["hostedUrl"],
        "board_id": job["id"],
        "location": _places(
            place.get("allLocations") or [place.get("location")],
            job.get("workplaceType") == "remote",
        ),
        "salary": pay_range(
            pay.get("min"), pay.get("max"), pay.get("currency"), pay.get("interval")
        )
        or plain_text(job.get("salaryDescription")),
        "description": plain_text(
            " ".join([job.get("description") or "", *sections, job.get("additional") or ""])
        ),
        "published_at": to_datetime(job.get("createdAt")),
    }


def _workable(job: dict, slug: str) -> dict:
    places = [
        ", ".join(filter(None, [p.get("city"), p.get("country")]))
        for p in job.get("locations") or [job]
    ]
    return {
        "title": plain_text(job["title"]),
        # Its own links leave out the company, and then posting_from_url can't read them.
        "url": f"https://apply.workable.com/{quote(slug, safe='')}/j/{job['shortcode']}",
        "board_id": job["shortcode"],
        "location": _places(places, bool(job.get("telecommuting"))),
        "description": plain_text(job.get("description")),
        "published_at": to_datetime(job.get("published_on")),
    }


READERS = {"ashby": _ashby, "greenhouse": _greenhouse, "lever": _lever, "workable": _workable}
