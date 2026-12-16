"""Cleans links, and decides when two lead to the same job posting."""

import re
from itertools import pairwise
from urllib.parse import parse_qsl, unquote, unquote_plus, urlencode, urlunsplit

from app.sources import web_link
from app.sources.career_boards import board_from_url, posting_from_url

# A page that lists or describes jobs, such as /jobs, /open-positions or /job-details.aspx: a
# name of these characters with one of these words in it, or "o". Two checks rather than one
# pattern with the word in the middle, whose time grows with the square of the name's length.
PAGE_NAME = re.compile(r"[a-z._-]*")
JOB_WORD = re.compile(r"career|job|opening|opportunit|position|posting|requisition|role|vacanc")
# One person's job: /careers/data-engineer is a posting, but /careers/engineering is not.
JOB_TITLE = re.compile(
    r"(?:accountant|administrator|advis[eo]r|advocate|agent|analyst|architect|assistant|associate"
    r"|consultant|coordinator|designer|developer|director|editor|engineer|executive|expert|head-of"
    r"|intern|lead|manager|marketer|officer|owner|producer|programmer|recruiter|representative"
    r"|researcher|scientist|specialist|strategist|technician|tester|trainer|writer)(?![a-z])"
)
# Pages that mention a job title without being its posting
ABOUT_JOBS = re.compile(
    r"\b(?:become|day|how|interview|jobs|meet|our|positions|roles|stories|what|why|your)\b"
    r"|\b(?:program|programme|team)$"
)
# What follows one of these is the id of a group of jobs.
GROUPS = {
    "all", "board", "blog", "categories", "category", "companies", "company", "department",
    "departments", "events", "jobboard", "location", "locations", "news", "office", "offices",
    "page", "people", "search", "site", "sites", "stories", "team", "teams",
}  # fmt: skip
SIGN_UP = {"authwall", "login", "register", "sign-in", "sign-up", "signin", "signup"}
# Removed first, so that /careers/graduates-2026 doesn't seem to have an id.
YEAR = re.compile(r"(?<!\d)(?:19|20)\d\d(?:-\d\d)*(?!\d)")
POSTING_ID = re.compile(r"^\d{3}$|(?:\d[a-z]*){4}")
# Query parameters that name one posting, such as jobId, gh_jid and career_job_req_id
ID_NAMES = re.compile(
    r".*(?:job|opening|opportunity|position|posting|req|requisition|vacancy)[_-]?id"
    r"|(?:.*_)?jid|jk|jl|job|req|vacancy"
)
# Query parameters that only say where a visit came from, such as utm_source=newsletter
TRACKING = re.compile(
    r"utm_.*|_ga|_gl|_hsenc|_hsmi|__hs[a-z]+|dclid|fbclid|gad_campaignid|gad_source|gbraid"
    r"|gclid|gclsrc|gh_src|hsctatracking|igshid|lever-origin|lever-source|li_fat_id|mc_cid"
    r"|mc_eid|mkt_tok|msclkid|srsltid|trackingid|trk|trkinfo|ttclid|twclid|wbraid|yclid"
)
# Some sites name a job's reference number with one of these, so they go only when they name a
# source, as in ref=newsletter, and stay when they have a number, as in ref=4521.
SOURCE = {"ref", "referer", "referrer", "source", "src"}


def clean_link(url: str | None) -> str | None:
    """The link without its tracking parameters. Anything that isn't a web link is kept as is."""
    if not (link := web_link(url)):
        return url
    parameters = link.query.split("&")
    if not any(_tracks(parameter) for parameter in parameters):
        return url
    kept = [parameter for parameter in parameters if parameter and not _tracks(parameter)]
    return urlunsplit(link._replace(query="&".join(kept)))


def _tracks(parameter: str) -> bool:
    name, _, value = parameter.partition("=")
    name = unquote_plus(name).lower().removesuffix("[]")
    if name in SOURCE:
        return not re.search(r"\d", unquote_plus(value))
    return TRACKING.fullmatch(name) is not None


def link_key(url: str | None) -> str | None:
    """The same for every link to one posting. None if the link may lead to several."""
    if not (link := web_link(url)):
        return None
    if board_from_url(url):
        posting = posting_from_url(url)
        return "/".join(posting).lower() if posting else None

    host = (link.hostname or "").removeprefix("www.")  # web_link only returns links with one
    path = [part for part in unquote(link.path).lower().split("/") if part]
    while path and path[-1] in ("application", "apply", "job"):
        path.pop()
    if SIGN_UP & set(path):
        return None
    page = "/".join([host, *path])
    if _has_posting_id(host, path) or _ends_in_job_title(host, path):
        return page
    job_page = any(_job_page(part) for part in path) and path[-1] not in GROUPS
    query = parse_qsl(link.query.lower())
    ids = [
        (name, value)
        for name, value in query
        if (ID_NAMES.fullmatch(name) or (name == "id" and job_page)) and re.search(r"\d", value)
    ]
    if not ids:
        return None
    # Some sites host many companies, each with its own posting 1234.
    company = [(name, value) for name, value in query if name == "company"]
    return f"{page}?{urlencode(sorted(ids + company))}"


def _job_page(part: str) -> bool:
    return part == "o" or bool(PAGE_NAME.fullmatch(part) and JOB_WORD.search(part))


def _has_posting_id(host: str, path: list[str]) -> bool:
    """Whether an id follows the last job page, as in /jobs/view/12345."""
    pages = [i for i, part in enumerate(path) if _job_page(part)]
    if not pages and "jobs" not in host:
        return False
    return any(
        POSTING_ID.search(YEAR.sub("", part)) and before not in GROUPS and "jobs" not in part
        for before, part in pairwise(path[pages[-1] if pages else 0 :])
    )


def _ends_in_job_title(host: str, path: list[str]) -> bool:
    """Whether a careers site's link ends like /careers/senior-engineer."""
    *pages, last = path or [""]
    return (
        ("career" in host or "jobs" in host or any(_job_page(page) for page in pages))
        and not GROUPS.intersection(pages[-1:])
        and JOB_TITLE.search(last) is not None
        and not ABOUT_JOBS.search(last)
    )
