"""Project portals, where companies and brokers advertise freelance and contract projects.

Both are read like the job feeds, for the prompt's keywords, newest first, at most every six
hours. Their terms limit use to your own purposes and forbid passing listings on, which a
single-user app that never republishes them keeps to. Contact people's names, emails and phone
numbers are never read.
"""

import json
import re
from typing import Any, Literal
from urllib.parse import parse_qs, urlsplit

import httpx

from app.pay import CURRENCY, parse_pay
from app.sources import Posting, get_json, get_text, pay_range, plain_text, post_json, to_datetime
from app.sources.job_data import structured_posting

FREELANCERMAP = "https://www.freelancermap.de"
# Fully remote projects only, from every country, newest first: one page of about 20.
FREELANCERMAP_SEARCH = (
    f"{FREELANCERMAP}/projekte?query={{}}&remoteInPercent=100&countries%5B%5D=&sort=1"
)
GULP = "https://www.gulp.de"
# Its project list is a page that only works in a browser, which asks this for its projects.
GULP_SEARCH = f"{GULP}/gulp2/rest/internal/projects/search?query={{}}"
# A project's page, by who advertises it: GULP itself as a broker, another broker or the client.
GULP_LINK = re.compile(
    r"https://www\.gulp\.de/gulp2/g/projekte/(agentur|talentfinder|direkt)/([A-Za-z0-9]{1,40})/?",
)
GULP_API = {"agentur": "agency", "talentfinder": "direkt", "direkt": "direkt"}
GULP_COMPANIES = {"AGENCY": "Randstad Professional (GULP)", "DIREKT": "Client on GULP Direkt"}
GULP_LIMIT = 20
# Each project is read once, as its page has the full text and the rate.
_gulp_details: dict[str, dict] = {}
MAX_SAVED_DETAILS = 1000

# A share of remote work, as in "100% remote", "Remote 80 %" or "remote (90%)".
REMOTE_SHARE = re.compile(
    r"(\d{1,3})\s?%\s?(?:remote|home ?office)\b|\bremote(?:anteil)?:?\s?\(?(\d{1,3})\s?%",
    re.IGNORECASE,
)
# Words that say a figure is a rate rather than, say, a budget for the whole project.
RATE_WORDS = re.compile(
    r"rate|satz|honorar|verg[uü]tung|/\s?(?:h|std|stunde|tag|day|pt)\b|per (?:hour|day)|"
    r"pro (?:stunde|tag)|hourly|daily",
    re.IGNORECASE,
)


def remote_share(*texts: str) -> int | None:
    """The largest share of remote work the texts name, or None if they name none."""
    shares = [
        int(a or b) for text in texts for a, b in REMOTE_SHARE.findall(text) if int(a or b) <= 100
    ]
    return max(shares) if shares else None


def rate_in(text: str) -> str:
    """The first hourly or daily rate a text names, such as "EUR 85 (hour)", else ""."""
    for currency in CURRENCY.finditer(text):
        around = text[max(0, currency.start() - 30) : currency.end() + 12]
        pay = parse_pay(around)
        if pay and pay.period in ("hour", "day") and RATE_WORDS.search(around):
            return pay_range(pay.minimum, pay.maximum, pay.currency, pay.period)
    return ""


def _contract_terms(where: str, start: object, duration: object) -> str:
    terms = [("Client location", where), ("Start", start), ("Duration", duration)]
    return " ".join(f"{name}: {plain_text(str(value))}." for name, value in terms if value)


# --- freelancermap ------------------------------------------------------------------------------


def react_props(markup: str, component: str) -> Any:
    """The data a page passes to one of its React components, or None."""
    found = re.search(
        rf"<script[^>]*data-component-name=\"{re.escape(component)}\"[^>]*>(.*?)</script>",
        markup,
        re.DOTALL,
    )
    try:
        return json.loads(found.group(1)) if found else None
    except ValueError:
        return None


def freelancermap_projects(address: str) -> list:
    """The projects on the list's first page."""
    data = react_props(get_text(address), "ProjectSearch")
    if not isinstance(data, dict):
        raise ValueError("No project list on the page")
    return data["initialState"]["result"]["projects"]


def freelancermap_project(project: dict) -> Posting:
    """Raises for anything but a fully remote freelance project."""
    kind = project["projectContractType"]
    # Others are permanent jobs and temporary employment through an agency.
    if kind.get("type") != "contracting" or kind.get("remoteInPercent") != 100:
        raise ValueError("Not a fully remote freelance project")
    path = str(project["links"]["project"])
    if not path.startswith("/projekt/"):
        raise ValueError("Not a project's page")
    poster = project.get("poster") or {}
    country = (project.get("country") or {}).get("nameEn")
    where = ", ".join(filter(None, [plain_text(project.get("city")), country]))
    duration = project.get("durationText") or (
        f"{project['duration']} months" if project.get("duration") else ""
    )
    text = plain_text(project.get("description"))
    terms = _contract_terms(where, project.get("beginningText"), duration)
    return Posting(
        source="freelancermap",
        company=plain_text(project.get("company") or poster.get("company")),
        title=plain_text(project["title"]),
        url=f"{FREELANCERMAP}{path}",
        location="Remote",
        salary=rate_in(text),
        description=f"{terms} {text}".strip(),
        published_at=to_datetime(project.get("created")),
        remote=True,
        remote_share=100,
        contract=True,
        skills=[
            plain_text(skill.get("en") or skill.get("de"))
            for skill in project.get("skills") or []
            if isinstance(skill, dict)
        ],
    )


def freelancermap_active(url: str, markup: str) -> bool | None:
    """Whether a freelancermap project's page says it is open. Closed projects stay online with
    the same text, and only the page's data says they are closed. None for any other page."""
    if not url.startswith(f"{FREELANCERMAP}/projekt/"):
        return None
    data = react_props(markup, "ProjectShow")
    project = data.get("project") if isinstance(data, dict) else None
    active = project.get("active") if isinstance(project, dict) else None
    return active if isinstance(active, bool) else None


# --- GULP ---------------------------------------------------------------------------------------


def gulp_api(url: str) -> str | None:
    """Where GULP's pages read a project from, for a link to a project's page."""
    if not (found := GULP_LINK.fullmatch(url.split("?")[0])):
        return None
    kind, project_id = found.groups()
    return f"{GULP}/gulp2/rest/internal/projects/{GULP_API[kind]}/{project_id}?language=EN"


def gulp_projects(address: str) -> list:
    """The newest projects that allow remote work, each with its page's details if they could
    be read."""
    query = parse_qs(urlsplit(address).query)["query"][0]
    search = {
        "query": query,
        "page": 0,
        "limit": GULP_LIMIT,
        "order": "DATE_DESC",
        "countries": [],
        "cities": [],
        "language": "EN",
        "remote": True,
        "projectTypes": [],
    }
    projects = post_json(address.split("?")[0], search)["projects"][:GULP_LIMIT]
    return [{**project, "details": gulp_details(str(project.get("url")))} for project in projects]


def gulp_details(url: str) -> dict | None:
    """A project's details, or None if they can't be read."""
    if not (api := gulp_api(url)):
        return None
    if api not in _gulp_details:
        try:
            details = get_json(api)
        except httpx.HTTPError, ValueError:
            return None
        if len(_gulp_details) >= MAX_SAVED_DETAILS:
            _gulp_details.clear()
        _gulp_details[api] = details if isinstance(details, dict) else {}
    return _gulp_details[api]


def gulp_project(project: dict) -> Posting:
    url = str(project["url"])
    if not gulp_api(url):
        raise ValueError("Not a project's page")
    details = project.get("details") or {}
    data = _job_data(details)
    listed = structured_posting(data, url)[0]
    company = project.get("companyName") or GULP_COMPANIES.get(project.get("type") or "")
    location = plain_text(project.get("location"))
    title = plain_text(project["title"])
    text = listed.description or plain_text(details.get("description") or project["description"])
    start, duration = project.get("startDate"), details.get("duration")
    return Posting(
        source="GULP",
        company=plain_text(company),
        title=title,
        url=url,
        # GULP only says remote work is possible, so the location's place still counts.
        location=f"{location}; remote work possible" if location else "Remote work possible",
        salary=listed.salary if parse_pay(listed.salary) else rate_in(text),
        description=f"{_contract_terms(location, start, duration)} {text}".strip(),
        published_at=to_datetime(project.get("originalPublicationDate")),
        remote_share=remote_share(title, location, text),
        contract=True,
        skills=data.get("skill_list") or [],
    )


def skill_list(markup: object) -> list[str]:
    """The skills of a list in HTML, or of text separated by commas."""
    if not isinstance(markup, str):
        return []
    items = re.findall(r"<li[^>]*>(.*?)</li>", markup, re.DOTALL | re.IGNORECASE)
    names = [plain_text(i) for i in items] if items else plain_text(markup).split(",")
    return [name.strip() for name in names if name.strip()]


def _job_data(details: dict) -> dict:
    """The project's JSON-LD JobPosting, which GULP's API sends as text, with its skills added to
    the description. Its hiring organization is always GULP, so it isn't used."""
    try:
        data = json.loads(details.get("metaJobPosting") or "{}")
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    data["skill_list"] = skill_list(data.get("skills"))
    skills = plain_text(data.get("skills"))
    description = plain_text(data.get("description"))
    data["description"] = f"{description} Skills: {skills}" if skills else description
    data.pop("hiringOrganization", None)
    return data


def read_gulp(url: str) -> Posting | None:
    """One project from its link, or None if it can't be read."""
    if not (details := gulp_details(url)):
        return None
    broker = details.get("type") == "TALENT_FINDER"
    listed = {
        "url": url,
        "type": details.get("type"),
        # Only another broker's projects name a company: the others say GULP or "the client".
        "companyName": details.get("companyName") if broker else None,
        "title": details.get("title") or "",
        "location": details.get("location"),
        "description": details.get("description") or "",
        "startDate": details.get("startDate"),
        "originalPublicationDate": details.get("originalPublicationDate"),
        "details": details,
    }
    try:
        return gulp_project(listed)
    except KeyError, TypeError, ValueError:
        return None


def check_gulp(url: str) -> Literal["open", "removed", "unclear"] | None:
    """ "open" or "removed" for a link to a GULP project, from whether GULP still has it,
    "unclear" if GULP can't be asked, and None for any other link."""
    if not (api := gulp_api(url)):
        return None
    try:
        get_json(api)
    except httpx.HTTPStatusError as e:
        return "removed" if e.response.status_code in (404, 410) else "unclear"
    except httpx.HTTPError, ValueError:
        return "unclear"
    return "open"
