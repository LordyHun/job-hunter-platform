"""What every reader of job postings shares."""

import html
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from typing import Any
from urllib.parse import SplitResult, urlsplit
from xml.etree import ElementTree

import httpx

from app.time_limits import time_limit

HEADERS = {"User-Agent": "feed-reader"}
# httpx's timeouts limit each wait for data. This limits a whole answer or page, redirects included.
FETCH_SECONDS = 60
# Other tags separate words: "<p>One</p><p>Two</p>" is two words, "<b>O</b>ne" is one.
INLINE_TAGS = {
    "a", "abbr", "b", "code", "em", "font", "i", "mark", "small", "span", "strong", "sub",
    "sup", "u",
}  # fmt: skip


@dataclass
class Posting:
    source: str
    company: str
    title: str
    url: str
    location: str = ""
    salary: str = ""
    description: str = ""
    board_id: str = ""
    published_at: datetime | None = None
    remote: bool = False  # from a site that only lists remote roles
    # The share of the work done remotely, in percent, where a project portal says.
    remote_share: int | None = None
    contract: bool = False  # a freelance or contract project rather than a job
    # "remote", "hybrid" or "onsite" where a board says so in a field of its own, else "".
    work_mode: str = ""
    # The skills a project portal tags a project with.
    skills: list[str] = field(default_factory=list)


class _TextReader(HTMLParser):
    def __init__(self):
        super().__init__()
        self.pieces: list[str] = []
        self.hidden = False

    def handle_starttag(self, tag, attrs):
        self.hidden = tag in ("script", "style")
        self._separate(tag)

    def handle_endtag(self, tag):
        self.hidden = False
        self._separate(tag)

    def handle_data(self, data):
        if not self.hidden:
            self.pieces.append(data)

    def _separate(self, tag):
        if tag not in INLINE_TAGS:
            self.pieces.append(" ")


def plain_text(markup: object) -> str:
    if not isinstance(markup, str):
        return ""
    reader = _TextReader()
    reader.feed(markup if "<" in markup else html.unescape(markup))
    reader.close()
    return " ".join("".join(reader.pieces).split())


def web_link(url: str | None) -> SplitResult | None:
    """The parts of an http(s) link with a usable host name, or None for anything else."""
    try:
        parts = urlsplit(str(url or "").strip())
        if parts.scheme not in ("http", "https") or not parts.hostname:
            return None
        # Raises for a name that can't be looked up, such as jobs..acme.com: an empty or
        # overlong part. Looking it up would raise the same error.
        parts.hostname.encode("idna")
    except ValueError:  # UnicodeError is one
        return None
    return parts


def to_datetime(value: object) -> datetime | None:
    """Reads ISO and RSS dates and Unix times (seconds or milliseconds), UTC if they don't say."""
    try:
        if isinstance(value, int | float):
            return datetime.fromtimestamp(value / 1000 if value > 1e11 else value, UTC)
        try:
            moment = datetime.fromisoformat(str(value))
        except ValueError:
            moment = parsedate_to_datetime(str(value))  # as in "Fri, 01 May 2026 12:00:00 +0000"
    except ValueError, OverflowError, OSError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def pay_range(
    low: float | str | None, high: float | str | None, currency: str | None, note: str | None = ""
) -> str:
    """Such as "EUR 50,000 - 60,000 (annual)". Services use null or 0 for unknown pay."""
    amounts = [f"{float(a):,.2f}".removesuffix(".00") for a in (low, high) if a and float(a)]
    if not amounts:
        return ""
    text = f"{currency or ''} {' - '.join(dict.fromkeys(amounts))}".strip()
    return f"{text} ({note})" if note else text


def too_slow() -> httpx.TimeoutException:
    return httpx.TimeoutException(f"No full answer within {FETCH_SECONDS} seconds")


def _get(url: str) -> httpx.Response:
    with time_limit(FETCH_SECONDS, too_slow()):
        response = httpx.get(url, headers=HEADERS, timeout=30)
    response.raise_for_status()
    return response


def get_json(url: str) -> Any:
    return _get(url).json()


def get_text(url: str) -> str:
    return _get(url).text


def post_json(url: str, body: dict) -> Any:
    """For the few sites whose searches are only asked by POST."""
    with time_limit(FETCH_SECONDS, too_slow()):
        response = httpx.post(url, json=body, headers=HEADERS, timeout=30)
    response.raise_for_status()
    return response.json()


def get_jobs(url: str) -> list:
    answer = get_json(url)
    return answer if isinstance(answer, list) else answer["jobs"]


def get_items(url: str, tag: str) -> list[dict]:
    """The elements named `tag` in an XML answer, such as the items of an RSS feed."""
    # Python's expat refuses entity bombs since 2.4.1, and ElementTree never loads external
    # entities, so a hostile feed can only fail to parse. ParseError is a SyntaxError.
    try:
        root = ElementTree.fromstring(_get(url).content)  # noqa: S314
    except ElementTree.ParseError as e:
        raise ValueError(f"Not XML: {e}") from e
    return [xml_record(element) for element in root.iter(tag)]


def xml_record(element: ElementTree.Element) -> dict:
    """An element's children by name, without namespaces.

    A child with children of its own becomes a list, of records or of the texts of its children.
    """
    record: dict[str, Any] = {}
    for child in element:
        name = str(child.tag).rpartition("}")[2]
        if len(child):
            record[name] = [xml_record(c) if len(c) else (c.text or "").strip() for c in child]
        else:
            record[name] = (child.text or "").strip()
    return record
