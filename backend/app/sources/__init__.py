"""What every reader of job postings shares."""

import html
from dataclasses import dataclass
from datetime import UTC, datetime
from html.parser import HTMLParser
from urllib.parse import SplitResult, urlsplit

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
    """Reads ISO dates and Unix times (seconds or milliseconds), as UTC if they don't say."""
    try:
        if isinstance(value, int | float):
            return datetime.fromtimestamp(value / 1000 if value > 1e11 else value, UTC)
        moment = datetime.fromisoformat(str(value))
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


def get_jobs(url: str) -> list:
    with time_limit(FETCH_SECONDS, too_slow()):
        response = httpx.get(url, headers=HEADERS, timeout=30)
    response.raise_for_status()
    answer = response.json()
    return answer if isinstance(answer, list) else answer["jobs"]
