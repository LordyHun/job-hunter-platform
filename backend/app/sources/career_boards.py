"""Companies' own career boards: what their links mean, and the roles they list."""

import re
from urllib.parse import parse_qsl, quote, unquote

import httpx

from app.sources import Posting, get_items, get_jobs, pay_range, plain_text, to_datetime, web_link

UUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
# Each finds the company, then the posting's id if there is one.
LINKS = {
    "ashby": rf"jobs\.ashbyhq\.com/([^/]+)(?:/({UUID})(?![^/]))?",
    "greenhouse": r"(?:job-)?boards(?:\.eu)?\.greenhouse\.io/([^/]+)(?:/jobs/(\d+)(?![^/]))?",
    "lever": rf"jobs(?:\.eu)?\.lever\.co/([^/]+)(?:/({UUID})(?![^/]))?",
    "personio": r"([a-z0-9-]+)\.jobs\.personio\.(?:de|com)(?:/job/(\d+)(?![^/]))?",
    # The posting's address is /jobs/<id>-<title>. Boards in North America are left out.
    "teamtailor": r"(?!(?:www|app|api)\.)([a-z0-9-]+)\.teamtailor\.com(?:/jobs/(\d+)(?![^/-]))?",
    # Short links, /j/<id>, don't say which company they belong to.
    "workable": r"apply\.workable\.com/(?!(?:api|j)(?:/|$))([^/]+)(?:/j/(\w+)(?![^/]))?",
}
# A board shown inside the company's own page: only the posting's id is in that page's address,
# as in acme.com/careers?ashby_jid=<id>. The query parameter, and what the id looks like.
EMBEDS = {"ashby": ("ashby_jid", UUID), "greenhouse": ("gh_jid", r"\d+")}
# Where such a page names its board: the script, frame or API address it loads the board from.
EMBEDDED_BOARDS = {
    "ashby": r"(?:jobs\.ashbyhq\.com|api\.ashbyhq\.com/posting-api/job-board)/([\w.%-]+)",
    "greenhouse": r"(?:boards(?:\.eu)?\.greenhouse\.io/embed/job_board(?:/js)?\?"
    r"(?:[^\s\"'<>]*?&(?:amp;)?)?for=|boards-api\.greenhouse\.io/v1/boards/)([\w.%-]+)",
}
NOT_BOARDS = {"api", "embed", "posting-api"}
POSTING_LINKS = {
    "ashby": "https://jobs.ashbyhq.com/{}/{}",
    "greenhouse": "https://job-boards.greenhouse.io/{}/jobs/{}",
}
# A board's own page, which `board_from_url` reads back.
BOARD_LINKS = {
    "ashby": "https://jobs.ashbyhq.com/{}",
    "greenhouse": "https://job-boards.greenhouse.io/{}",
    "lever": "https://jobs.lever.co/{}",
    "personio": "https://{}.jobs.personio.de",
    "teamtailor": "https://{}.teamtailor.com",
    "workable": "https://apply.workable.com/{}",
}
APIS = {
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{}?includeCompensation=true",
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{}/jobs"
    "?content=true&pay_transparency=true",
    "lever": "https://api.lever.co/v0/postings/{}?mode=json",
    "personio": "https://{}.jobs.personio.de/xml",
    "teamtailor": "https://{}.teamtailor.com/jobs.rss",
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


def embedded_posting(url: str | None) -> tuple[str, str] | None:
    """The kind of board and the posting's id, for a board shown inside the company's own page."""
    if _read_link(url) or not (link := web_link(url)):
        return None
    query = dict(parse_qsl(link.query))
    for kind, (name, pattern) in EMBEDS.items():
        if re.fullmatch(pattern, posting_id := query.get(name, "").strip(), re.IGNORECASE):
            return kind, posting_id
    return None


def boards_named_in(kind: str, markup: str) -> list[str]:
    """The names of the boards of this kind that a page loads, first named first."""
    names = (unquote(name) for name in re.findall(EMBEDDED_BOARDS[kind], markup, re.IGNORECASE))
    return [name for name in dict.fromkeys(names) if name.lower() not in NOT_BOARDS]


def board_link(kind: str, slug: str) -> str:
    return BOARD_LINKS[kind].format(quote(slug, safe=""))


def posting_link(kind: str, slug: str, posting_id: str) -> str:
    """The posting's own page on the board, which `posting_from_url` reads back."""
    return POSTING_LINKS[kind].format(quote(slug, safe=""), posting_id)


# What each board calls remote, hybrid and on-site work, in the field read for work_mode.
WORK_MODES = {
    "remote": "remote",
    "hybrid": "hybrid",
    "onsite": "onsite",
    "fully": "remote",  # Teamtailor's remoteStatus
    "none": "onsite",
}


def work_mode(value: object) -> str:
    """ "remote", "hybrid" or "onsite", or "" when the board doesn't say."""
    return WORK_MODES.get(str(value or "").lower().replace("-", "").replace("_", ""), "")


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
    if kind == "personio":
        return _personio_jobs(address)
    if kind == "teamtailor":
        return get_items(address, "item")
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
        "work_mode": work_mode(job.get("workplaceType")),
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
        "work_mode": work_mode(job.get("workplaceType")),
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


def _personio_jobs(address: str) -> list[dict]:
    # A posting's text is only in the feed of the language it was written in: English ones in the
    # English feed, the others in the default feed, which is usually German.
    english = {job.get("id"): job for job in get_items(f"{address}?language=en", "position")}
    return [
        english[job.get("id")] if _personio_text(english.get(job.get("id"), {})) else job
        for job in get_items(address, "position")
    ]


def _personio_text(job: dict) -> str:
    parts = _records(job.get("jobDescriptions"))
    sections = [f"<p>{part.get('name') or ''}</p>{part.get('value') or ''}" for part in parts]
    return plain_text(job.get("jobDescriptionCombined") or " ".join(sections))


def _personio(job: dict, slug: str) -> dict:
    offices = [job.get("office"), *_texts(job.get("additionalOffices"))]
    return {
        "title": plain_text(job["name"]),
        "url": f"https://{slug}.jobs.personio.de/job/{int(job['id'])}",
        "board_id": job["id"],
        "location": _places(offices, False),  # Personio has no field for remote work
        "description": _personio_text(job),
        "published_at": to_datetime(job.get("createdAt")),
    }


def _teamtailor(item: dict, slug: str) -> dict:
    # Links can be on the company's own domain, which posting_from_url can't read.
    if not (found := re.search(r"/jobs/(\d+)", item["link"])):
        raise ValueError(f"No posting id in {item['link']}")
    posting_id = found.group(1)
    places = [p.get("name") for p in _records(item.get("locations"))]
    return {
        "title": plain_text(item["title"]),
        "url": f"https://{slug}.teamtailor.com/jobs/{posting_id}",
        "board_id": posting_id,
        "location": _places(places, item.get("remoteStatus") == "fully"),
        # Its "temporary" is remote for now, which says nothing about later.
        "work_mode": work_mode(item.get("remoteStatus")),
        "description": plain_text(item.get("description")),
        "published_at": to_datetime(item.get("pubDate")),
    }


def _records(value: object) -> list[dict]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _texts(value: object) -> list[str]:
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


READERS = {
    "ashby": _ashby,
    "greenhouse": _greenhouse,
    "lever": _lever,
    "personio": _personio,
    "teamtailor": _teamtailor,
    "workable": _workable,
}
