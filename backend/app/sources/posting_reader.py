"""Reads one posting from its link, without AI: from its career board, or from its page."""

import json
import re
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.sources import Posting, pay_range, plain_text, to_datetime
from app.sources.blocked_sites import is_blocked
from app.sources.career_boards import posting_from_url
from app.sources.posting_check import (
    Boards,
    UnsafeUrl,
    board_postings,
    fetch_public_page,
    find_on_board,
)

# Less than this is a page that only works in a browser, or an error page, not a posting.
MIN_TEXT_LENGTH = 500
TEXT_LENGTH = 20_000
JSON_LD = re.compile(
    r"<script[^>]*type\s*=\s*[\"']?application/ld\+json[^>]*>(.*?)</script>",
    re.IGNORECASE | re.DOTALL,
)


@dataclass
class ReadPosting:
    """What could be read. `posting` is None when the company and title aren't known."""

    posting: Posting | None = None
    text: str = ""
    contract_type: str = ""
    board_url: str | None = None  # for a board shown inside the company's own page
    how: str = ""  # for the run's summary
    problems: list[str] = field(default_factory=list)


def read_posting(url: str) -> ReadPosting:
    """Never raises for a page or board that can't be read: says so in `problems` instead."""
    if is_blocked(url):
        return ReadPosting(problems=["Not read: this site's terms forbid automated access"])
    boards: Boards = {}
    if found := posting_from_url(url):
        kind, slug, posting_id = found
        on_board = board_postings(kind, slug, boards)
        posting = next(
            (p for p in on_board or [] if p.board_id.lower() == posting_id.lower()), None
        )
        if posting:
            return _from_posting(posting, how="its career board")
        problem = "The career board couldn't be read" if on_board is None else "Not on its board"
        return ReadPosting(problems=[problem])
    if found_embedded := find_on_board(url, boards):
        board_url, posting = found_embedded
        read = _from_posting(posting, how="the career board shown on the page")
        read.board_url = board_url
        return read
    return _from_page(url)


def _from_posting(posting: Posting, how: str) -> ReadPosting:
    return ReadPosting(posting, posting.description[:TEXT_LENGTH], how=how)


def _from_page(url: str) -> ReadPosting:
    try:
        status, _, markup = fetch_public_page(url)
    except (httpx.HTTPError, httpx.InvalidURL, UnsafeUrl, OSError, LookupError) as e:
        return ReadPosting(problems=[f"The page couldn't be read: {type(e).__name__}"])
    if status >= 400:
        return ReadPosting(problems=[f"The page answered {status}"])
    if found := job_posting_data(markup):
        posting, contract_type = _structured(found, url)
        if posting.title and posting.company:
            read = _from_posting(posting, how="the page's job data")
            read.contract_type = contract_type
            return read
    text = plain_text(markup)
    if len(text) < MIN_TEXT_LENGTH:
        return ReadPosting(problems=["The page only shows the posting in a browser"])
    return ReadPosting(text=text[:TEXT_LENGTH], how="the page's text")


def job_posting_data(markup: str) -> dict[str, Any] | None:
    """The page's schema.org JobPosting, which many job sites add for search engines."""
    for script in JSON_LD.findall(markup):
        try:
            data = json.loads(script)
        except ValueError:
            continue
        if found := _find_job_posting(data):
            return found
    return None


def _find_job_posting(data: Any) -> dict[str, Any] | None:
    if isinstance(data, list):
        return next(filter(None, map(_find_job_posting, data)), None)
    if not isinstance(data, dict):
        return None
    kinds = data.get("@type")
    if "JobPosting" in (kinds if isinstance(kinds, list) else [kinds]):
        return data
    return _find_job_posting(data.get("@graph"))


def _structured(data: dict[str, Any], url: str) -> tuple[Posting, str]:
    organization = data.get("hiringOrganization")
    company = organization.get("name") if isinstance(organization, dict) else organization
    contract = data.get("employmentType")
    contract = ", ".join(map(str, contract)) if isinstance(contract, list) else contract
    posting = Posting(
        source="Added by you",
        company=plain_text(str(company or "")),
        title=plain_text(str(data.get("title") or "")),
        url=url,
        location=_places(data),
        salary=_pay(data.get("baseSalary")),
        description=plain_text(str(data.get("description") or "")),
        published_at=to_datetime(data.get("datePosted")) if data.get("datePosted") else None,
    )
    return posting, plain_text(str(contract or "")).replace("_", " ").lower()


def _places(data: dict[str, Any]) -> str:
    places = [
        _place(item)
        for key in ("jobLocation", "applicantLocationRequirements")
        for item in _as_list(data.get(key))
    ]
    remote = str(data.get("jobLocationType") or "").upper() == "TELECOMMUTE"
    return "; ".join(dict.fromkeys(filter(None, [*places, "Remote" if remote else ""])))


def _as_list(value: Any) -> list:
    return value if isinstance(value, list) else [value] if value else []


def _place(item: Any) -> str:
    if not isinstance(item, dict):
        return plain_text(str(item or ""))
    address = item.get("address")
    if not isinstance(address, dict):
        return plain_text(str(item.get("name") or address or ""))
    parts = [address.get(k) for k in ("addressLocality", "addressRegion", "addressCountry")]
    names = [p.get("name") if isinstance(p, dict) else p for p in parts]
    return ", ".join(dict.fromkeys(plain_text(str(n)) for n in names if n))


def _pay(salary: Any) -> str:
    if not isinstance(salary, dict):
        return ""
    value = salary.get("value")
    if isinstance(value, dict):
        low, high = value.get("minValue") or value.get("value"), value.get("maxValue")
        unit = str(value.get("unitText") or "").lower()
    else:
        low, high, unit = value, None, ""
    try:
        return pay_range(low, high, salary.get("currency"), unit)
    except TypeError, ValueError:
        return ""
