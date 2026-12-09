"""Checks, without using any AI, whether saved postings are still open."""

import ipaddress
import socket
from collections import Counter
from typing import Any
from urllib.parse import urljoin

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.jobs import CheckResult, record_check
from app.links import link_key
from app.models import Job, Run, User, now
from app.sources import FETCH_SECONDS, HEADERS, Posting, plain_text, too_slow, web_link
from app.sources.blocked_sites import is_blocked
from app.sources.career_boards import (
    boards_named_in,
    embedded_posting,
    posting_from_url,
    posting_link,
    read_board,
)
from app.sources.closed_notice import says_closed
from app.sources.projects import check_gulp, freelancermap_active
from app.time_limits import time_limit

MAX_PAGE_BYTES = 2_000_000
OUTCOMES = {"open": "still open", "removed": "not found once", "unclear": "unclear"}


class UnsafeUrl(Exception):
    pass


class BlockedSite(UnsafeUrl):
    pass


def _require_public(url: str) -> None:
    """Job links come from the web, so never let one reach the home network or tailnet."""
    if not (link := web_link(url)):
        raise UnsafeUrl(url)
    for address in socket.getaddrinfo(link.hostname, None):
        if not ipaddress.ip_address(address[4][0]).is_global:
            raise UnsafeUrl(url)


def _require_public_peer(event: str, info: dict[str, Any]) -> None:
    """Checks the address each connection reached, before anything is sent on it.

    httpcore calls this as it works. It looks the name up again to connect, and a name can give a
    public address to the check above and a private one a moment later.
    """
    if event != "connection.connect_tcp.complete":
        return
    stream = info["return_value"]
    address = stream.get_extra_info("server_addr")[0]
    if not ipaddress.ip_address(address).is_global:
        stream.close()
        raise UnsafeUrl(address)


def fetch_public(url: str, max_bytes: int) -> tuple[int, str, bytes, str | None]:
    """Returns the status, final address, body (cut at `max_bytes`) and declared encoding."""
    with time_limit(FETCH_SECONDS, too_slow()), httpx.Client(headers=HEADERS, timeout=20) as client:
        for _ in range(6):
            if is_blocked(url):  # inside the loop, so that redirects are covered too
                raise BlockedSite(url)
            _require_public(url)
            with client.stream("GET", url, extensions={"trace": _require_public_peer}) as response:
                if response.is_redirect:
                    url = urljoin(url, response.headers["location"])
                    continue
                body = b""
                for chunk in response.iter_bytes():
                    body += chunk
                    if len(body) > max_bytes:
                        break
                return response.status_code, url, body[:max_bytes], response.encoding
    raise httpx.TooManyRedirects(url)


def fetch_public_page(url: str) -> tuple[int, str, str]:
    """Returns the status, final address and text of a page."""
    status, final_url, body, encoding = fetch_public(url, MAX_PAGE_BYTES)
    return status, final_url, body.decode(encoding or "utf-8", "replace")


def check_page(url: str) -> CheckResult:
    try:
        status, final_url, markup = fetch_public_page(url)
    except httpx.HTTPError, httpx.InvalidURL, UnsafeUrl, OSError, LookupError:
        return "unclear"
    if status in (404, 410):
        return "removed"
    text = plain_text(markup)
    if status >= 400:
        return "unclear"
    if says_closed(text):
        return "removed"
    if (active := freelancermap_active(final_url, markup)) is not None:
        return "open" if active else "removed"
    sent_elsewhere = link_key(url) and not link_key(final_url)
    needs_a_browser = len(text) < 500
    return "unclear" if sent_elsewhere or needs_a_browser else "open"


Boards = dict[tuple[str, str], list[Posting] | None]
# Boards tried for one embedded posting, so a page naming many can't start many reads.
MAX_EMBEDDED_BOARDS = 3


def check_posting(url: str, boards: Boards) -> CheckResult:
    """`boards` remembers boards already read, so each is read once per round."""
    if found_on_gulp := check_gulp(url):  # its page only shows the project in a browser
        return found_on_gulp
    if embedded_posting(url):
        # The page itself only shows the posting in a browser, so it can't say it's open.
        return "open" if find_on_board(url, boards) else "unclear"
    if not (posting := posting_from_url(url)):
        return check_page(url)
    kind, slug, posting_id = posting
    on_board = board_postings(kind, slug, boards)
    if on_board is None:
        return "unclear"
    is_open = any(p.board_id.lower() == posting_id.lower() for p in on_board)
    return "open" if is_open else "removed"


def board_postings(kind: str, slug: str, boards: Boards) -> list[Posting] | None:
    """The board's open roles, or None if it can't be read."""
    if (kind, slug) not in boards:
        try:
            boards[kind, slug] = read_board(kind, slug)
        except httpx.HTTPError, KeyError, ValueError:
            boards[kind, slug] = None
    return boards[kind, slug]


def find_on_board(url: str, boards: Boards) -> tuple[str, Posting] | None:
    """For a board shown inside the company's own page: the posting's link on the board itself,
    and the posting. The page is read for the boards it loads, and a board counts only if it lists
    this posting, so a wrong guess can never call a posting removed. None if none does."""
    if not (embedded := embedded_posting(url)):
        return None
    kind, posting_id = embedded
    try:
        status, _, markup = fetch_public_page(url)
    except httpx.HTTPError, httpx.InvalidURL, UnsafeUrl, OSError, LookupError:
        return None
    if status >= 400:
        return None
    for slug in boards_named_in(kind, markup)[:MAX_EMBEDDED_BOARDS]:
        for posting in board_postings(kind, slug, boards) or []:
            if posting.board_id.lower() == posting_id.lower():
                return posting_link(kind, slug, posting_id), posting
    return None


def check_job(job: Job, boards: Boards) -> CheckResult:
    """Checks a saved job, finding the board behind an embedded posting the first time."""
    if not job.url:
        return "unclear"
    if not job.board_url and embedded_posting(job.url):
        if not (found := find_on_board(job.url, boards)):
            return "unclear"
        job.board_url = found[0]
    return check_posting(job.board_url or job.url, boards)


def check_postings(db: Session, user: User, run: Run | None = None) -> Counter[str]:
    """Includes removed jobs, because some are reopened. Returns how many had each outcome."""
    jobs = db.scalars(
        select(Job).where(Job.user_id == user.id, Job.url.is_not(None), ~Job.removed_by_user)
    ).all()
    boards: dict = {}
    outcomes: Counter[str] = Counter()
    for job in jobs:
        if job.url is None:  # the query leaves these out
            continue
        if is_blocked(job.url):
            outcomes["not checked"] += 1
            continue
        was_removed = job.posting_status == "removed"
        result = check_job(job, boards)
        record_check(job, result, "posting check", run=run)
        is_removed = job.posting_status == "removed"
        if was_removed:
            outcomes["still removed" if is_removed else "reopened"] += 1
        else:
            outcomes["removed" if is_removed else OUTCOMES[result]] += 1
        db.commit()
    user.last_posting_check_at = now()
    db.commit()
    return outcomes
