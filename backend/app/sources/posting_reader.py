"""Reads one posting from its link, without AI: from its career board, or from its page."""

from dataclasses import dataclass, field

import httpx

from app.sources import Posting, plain_text
from app.sources.application_form import read_form
from app.sources.blocked_sites import is_blocked
from app.sources.career_boards import posting_from_url
from app.sources.job_data import job_posting_data, structured_posting
from app.sources.posting_check import (
    Boards,
    UnsafeUrl,
    board_postings,
    fetch_public_page,
    find_on_board,
)
from app.sources.projects import gulp_api, read_gulp

# Less than this is a page that only works in a browser, or an error page, not a posting.
MIN_TEXT_LENGTH = 500
TEXT_LENGTH = 20_000


@dataclass
class ReadPosting:
    """What could be read. `posting` is None when the company and title aren't known."""

    posting: Posting | None = None
    text: str = ""
    contract_type: str = ""
    form: str = ""  # the questions on its application form
    board_url: str | None = None  # for a board shown inside the company's own page
    how: str = ""  # for the run's summary
    problems: list[str] = field(default_factory=list)


def read_posting(url: str) -> ReadPosting:
    """Never raises for a page or board that can't be read: says so in `problems` instead."""
    if is_blocked(url):
        return ReadPosting(problems=["Not read: this site's terms forbid automated access"])
    boards: Boards = {}
    if gulp_api(url):  # its page only shows the project in a browser
        if gulp := read_gulp(url):
            read = _from_posting(gulp, how="GULP's project data")
            read.contract_type = "freelance or contract"
            return read
        return ReadPosting(problems=["GULP's project data couldn't be read"])
    if found := posting_from_url(url):
        kind, slug, posting_id = found
        on_board = board_postings(kind, slug, boards)
        posting = next(
            (p for p in on_board or [] if p.board_id.lower() == posting_id.lower()), None
        )
        if posting:
            read = _from_posting(posting, how="its career board")
            read.form = read_form(url)
            return read
        problem = "The career board couldn't be read" if on_board is None else "Not on its board"
        return ReadPosting(problems=[problem])
    if found_embedded := find_on_board(url, boards):
        board_url, posting = found_embedded
        read = _from_posting(posting, how="the career board shown on the page")
        read.board_url = board_url
        read.form = read_form(board_url)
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
        posting, contract_type = structured_posting(found, url)
        if posting.title and posting.company:
            read = _from_posting(posting, how="the page's job data")
            read.contract_type = contract_type
            return read
    text = plain_text(markup)
    if len(text) < MIN_TEXT_LENGTH:
        return ReadPosting(problems=["The page only shows the posting in a browser"])
    return ReadPosting(text=text[:TEXT_LENGTH], how="the page's text")
