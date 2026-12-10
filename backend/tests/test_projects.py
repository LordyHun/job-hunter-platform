"""freelancermap and GULP, the project portals, read from made-up pages and answers."""

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select

from app.models import Job, now
from app.scout import prompt_builder, worker
from app.scout.runners import Answer
from app.scout.schedule import new_run
from app.sources import Posting, feeds, posting_check, posting_reader, projects
from app.sources.projects import rate_in, remote_share
from app.sources.remote import left_out

FM_LIST = projects.FREELANCERMAP_SEARCH.format("python")
FM_PAGE = "https://www.freelancermap.de/projekt/python-backend-developer-m-w-d"
GULP_SEARCH = "https://www.gulp.de/gulp2/rest/internal/projects/search"
GULP_PAGE = "https://www.gulp.de/gulp2/g/projekte/agentur/C00012345"
GULP_API = "https://www.gulp.de/gulp2/rest/internal/projects/agency/C00012345"
BROKER_PAGE = "https://www.gulp.de/gulp2/g/projekte/talentfinder/6a0000000000000000000001"
BROKER_API = "https://www.gulp.de/gulp2/rest/internal/projects/direkt/6a0000000000000000000001"
CLIENT_PAGE = "https://www.gulp.de/gulp2/g/projekte/direkt/6a0000000000000000000002"
CLIENT_API = "https://www.gulp.de/gulp2/rest/internal/projects/direkt/6a0000000000000000000002"


def react_page(component: str, data: dict) -> str:
    # As the site writes it: slashes escaped, inside a script tag the browser doesn't run.
    props = json.dumps(data).replace("/", "\\/")
    return (
        "<html><body><h1>Projects</h1>"
        f'<script type="application/json" class="js-react-on-rails-component" '
        f'data-component-name="{component}" data-dom-id="x">{props}</script></body></html>'
    )


def fm_project(number: int, kind: str = "contracting", share: int = 100, **changes) -> dict:
    return {
        "id": number,
        "title": "Python Backend Developer (m/w/d)",
        "company": "Acme Brokers GmbH",
        "poster": {"company": "Acme Brokers GmbH", "firstName": None, "lastName": None},
        "city": "Springfield",
        "country": {"iso2": "DE", "nameEn": "Germany"},
        "created": "2026-12-09T10:00:00+01:00",
        "beginningText": "asap",
        "duration": 12,
        "durationText": None,
        "budget": None,
        "description": "<div><p>For our client we need a Python developer.</p>"
        "<p>Stundensatz: max. 95 €/h</p></div>",
        "projectContractType": {"type": kind, "remoteInPercent": share},
        "links": {"project": FM_PAGE.removeprefix(projects.FREELANCERMAP)},
        "embedding": [0.1, 0.2],
        "skills": [
            {"de": "Python", "en": "Python", "url": "/projekte/python"},
            {"de": "Datenbanken", "en": "Databases", "url": "/projekte/datenbanken"},
        ],
    } | changes


def fm_list(*items: dict) -> str:
    return react_page(
        "ProjectSearch", {"initialState": {"result": {"count": len(items), "projects": items}}}
    )


def gulp_listing(url: str, kind: str, **changes) -> dict:
    return {
        "id": url.rsplit("/", 1)[1],
        "type": kind,
        "title": "Senior <mark>Python</mark> Engineer &amp; Architect (m/f/d)",
        "location": "Springfield",
        "description": "a short part of the text with <mark>Python</mark>",
        "companyName": None,
        "url": url,
        "originalPublicationDate": "2026-12-09T12:30:22.501",
        "startDate": "04.01.2027",
        "isRemoteWorkPossible": True,
    } | changes


def gulp_details(kind: str, salary: dict | None = None, **changes) -> dict:
    job_data = {
        "@context": "http://schema.org",
        "@type": "JobPosting",
        "title": "Senior Python Engineer & Architect (m/f/d)",
        "description": "<ul><li>Location: 100% remote</li><li>Build the order service</li></ul>",
        "skills": "<ul><li>Python</li><li>PostgreSQL</li></ul>",
        "hiringOrganization": {"@type": "Organization", "name": "GULP Information Services"},
        "baseSalary": salary or {"currency": "EUR", "value": {"unitText": "HOUR"}},
        "datePosted": "2026-12-09",
    }
    return {
        "type": kind,
        "title": "Senior Python Engineer &amp; Architect (m/f/d)",
        "companyName": "GULP Gruppe",
        "location": "12345 Springfield",
        "description": "<p>Build the order service</p>",
        "duration": "31.12.2027",
        "startDate": "04.01.2027",
        "originalPublicationDate": "2026-12-09T12:30:22.501",
        "contactPerson": {"fullName": "Jane Roe", "email": "jane.roe@acme.test"},
        "metaJobPosting": json.dumps(job_data),
    } | changes


@pytest.fixture
def web(monkeypatch):
    """Answers by the start of the address, instead of going online. The rest get a 404."""
    web = SimpleNamespace(pages={}, requests=[], posted=[])

    def answer(method: str, url: str, body=None) -> httpx.Response:
        web.requests.append(url)
        found = next((web.pages[start] for start in web.pages if url.startswith(start)), None)
        if isinstance(found, Exception):
            raise found
        if isinstance(found, int):
            return httpx.Response(found, request=httpx.Request(method, url))
        request = httpx.Request(method, url)
        status = 404 if found is None else 200
        if isinstance(found, str):
            return httpx.Response(status, text=found, request=request)
        return httpx.Response(status, json=found, request=request)

    def post(url, json=None, **_):
        web.posted.append(json)
        return answer("POST", url, json)

    monkeypatch.setattr(httpx, "get", lambda url, **_: answer("GET", url))
    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setattr(feeds, "_answers", {})
    monkeypatch.setattr(projects, "_gulp_details", {})
    return web


# --- Reading the lists ---------------------------------------------------------------------------


def test_reads_fully_remote_freelance_projects_from_freelancermap(web):
    web.pages[FM_LIST] = fm_list(
        fm_project(1),
        fm_project(2, kind="permanent_position", title="Permanent role"),
        fm_project(3, kind="employee_leasing", title="Temporary employment"),
        fm_project(4, share=80, title="Mostly remote"),
        fm_project(5, links={"project": "/elsewhere"}),
    )
    [project] = [p for p in feeds.read_feeds(["python"]) if p.source == "freelancermap"]
    assert (project.company, project.title, project.url) == (
        "Acme Brokers GmbH",
        "Python Backend Developer (m/w/d)",
        FM_PAGE,
    )
    assert (project.location, project.remote, project.remote_share, project.contract) == (
        "Remote",
        True,
        100,
        True,
    )
    assert project.salary == "EUR 95 (hour)"
    assert project.skills == ["Python", "Databases"]
    assert project.description == (
        "Client location: Springfield, Germany. Start: asap. Duration: 12 months. "
        "For our client we need a Python developer. Stundensatz: max. 95 €/h"
    )
    assert project.published_at == datetime(2026, 12, 9, 9, tzinfo=UTC)
    assert "remoteInPercent=100" in FM_LIST
    assert "sort=1" in FM_LIST


def test_a_freelancermap_page_without_its_list_is_skipped(web):
    web.pages[FM_LIST] = "<html><body>Please try again later</body></html>"
    assert not [p for p in feeds.read_feeds(["python"]) if p.source == "freelancermap"]


def test_reads_gulp_projects_with_their_details_once(web, monkeypatch):
    clock = SimpleNamespace(hours=0)
    monkeypatch.setattr(feeds.time, "monotonic", lambda: clock.hours * 3600)
    web.pages = {
        GULP_SEARCH: {
            "totalCount": 3,
            "projects": [
                gulp_listing(GULP_PAGE, "AGENCY"),
                gulp_listing(
                    BROKER_PAGE,
                    "TALENT_FINDER",
                    companyName="Globex Consulting",
                    location="Vienna (remote 90%)",
                ),
                gulp_listing(CLIENT_PAGE, "DIREKT", location="Shelbyville"),
            ],
        },
        GULP_API: gulp_details("AGENCY"),
        BROKER_API: gulp_details(
            "TALENT_FINDER", salary={"currency": "CHF", "value": {"unitText": "HOUR", "value": 115}}
        ),
        # The client's details can't be read: the list's part of the text is used.
    }
    found = {p.url: p for p in feeds.read_feeds(["python"]) if p.source == "GULP"}
    agency, broker, client = found[GULP_PAGE], found[BROKER_PAGE], found[CLIENT_PAGE]
    assert [web.posted[0][k] for k in ("query", "order", "remote", "page")] == [
        "python",
        "DATE_DESC",
        True,
        0,
    ]
    assert agency.company == "Randstad Professional (GULP)"
    assert agency.title == "Senior Python Engineer & Architect (m/f/d)"
    assert agency.location == "Springfield; remote work possible"
    assert agency.description == (
        "Client location: Springfield. Start: 04.01.2027. Duration: 31.12.2027. "
        "Location: 100% remote Build the order service Skills: Python PostgreSQL"
    )
    assert (agency.contract, agency.remote, agency.remote_share, agency.salary) == (
        True,
        False,
        100,
        "",
    )
    assert "Jane" not in agency.description
    assert (agency.skills, client.skills) == (["Python", "PostgreSQL"], [])
    assert agency.published_at == datetime(2026, 12, 9, 12, 30, 22, 501000, tzinfo=UTC)
    assert (broker.company, broker.salary, broker.remote_share) == (
        "Globex Consulting",
        "CHF 115 (hour)",
        100,  # its text says 100% remote, which counts over the location's 90%
    )
    assert client.company == "Client on GULP Direkt"
    assert client.description.endswith("a short part of the text with Python")
    assert client.remote_share is None

    # Six hours later the list is asked again, and only new projects' details are read.
    clock.hours = 7
    before = len(web.requests)
    feeds.read_feeds(["python"])
    asked = web.requests[before:]
    assert GULP_SEARCH in asked
    assert not any(url.startswith((GULP_API, BROKER_API)) for url in asked)
    assert any(url.startswith(CLIENT_API) for url in asked)


def test_gulp_failures_skip_gulp_only(web):
    web.pages = {GULP_SEARCH: 503, FM_LIST: fm_list(fm_project(1))}
    sources = {p.source for p in feeds.read_feeds(["python"])}
    assert sources == {"freelancermap"}


# --- Rates and remote shares -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "rate"),
    [
        ("Honorar: max. 82€/Std. all in", "EUR 82 (hour)"),
        ("Maximum remote hourly rate: EUR 71.50 (with 30-day payment terms)", "EUR 72 (hour)"),
        ("Tagessatz: 650 - 700 EUR", "EUR 650 - 700 (day)"),
        ("Rate: £550 per day inside IR35", "GBP 550 (day)"),
        ("Bitte geben Sie Ihren Stundensatz an.", ""),
        ("Projektbudget 50.000 €", ""),
        ("Laptop worth €2,000 provided", ""),
    ],
)
def test_rates_in_project_text(text, rate):
    assert rate_in(text) == rate


@pytest.mark.parametrize(
    ("texts", "share"),
    [
        (["Wien (remote 90%)"], 90),
        (["Frankfurt am Main, Deutschland (Remote 80%)"], 80),
        (["Location: 100 % remote"], 100),
        (["80% Homeoffice", "Remoteanteil: 20%"], 80),
        (["Remote & ggf. onsite bei Workshops"], None),
        (["Workload: 100%, remote possible"], None),
    ],
)
def test_remote_shares(texts, share):
    assert remote_share(*texts) == share


def test_projects_partly_in_the_office_are_left_out_for_remote_from():
    def project(share: int | None) -> Posting:
        return Posting(
            source="GULP",
            company="Acme",
            title="Python Engineer",
            url="https://www.gulp.de/gulp2/g/projekte/agentur/C1",
            location="Springfield; remote work possible",
            remote_share=share,
            contract=True,
        )

    assert left_out(project(80), ["Portugal"]) == "not remote"
    assert left_out(project(100), ["Portugal"]) is None
    assert left_out(project(None), ["Portugal"]) is None


# --- Posting checks and reading one project ------------------------------------------------------


def test_freelancermap_projects_are_closed_by_their_page_data(monkeypatch):
    def page(active: bool) -> str:
        project = {"project": {"active": active, "title": "Python Backend Developer"}}
        return react_page("ProjectShow", project) + "<p>Build the order service.</p>" * 40

    pages: dict[str, str] = {}
    monkeypatch.setattr(posting_check, "fetch_public_page", lambda url: (200, url, pages[url]))
    pages[FM_PAGE] = page(active=True)
    assert posting_check.check_posting(FM_PAGE, {}) == "open"
    pages[FM_PAGE] = page(active=False)  # the same text, still online
    assert posting_check.check_posting(FM_PAGE, {}) == "removed"
    # Another site with the same data proves nothing.
    pages["https://acme.test/projekt/1"] = page(active=False)
    assert posting_check.check_posting("https://acme.test/projekt/1", {}) == "open"


def test_gulp_projects_are_checked_with_gulp(web):
    web.pages[GULP_API] = gulp_details("AGENCY")
    assert posting_check.check_posting(f"{GULP_PAGE}?utm_source=x", {}) == "open"
    web.pages[GULP_API] = 500
    assert posting_check.check_posting(GULP_PAGE, {}) == "unclear"
    del web.pages[GULP_API]
    assert posting_check.check_posting(GULP_PAGE, {}) == "removed"
    assert projects.gulp_api("https://www.gulp.de/gulp2/g/projekte/agentur/../../x") is None


def test_reads_one_gulp_project_from_its_link(web):
    web.pages[BROKER_API] = gulp_details("TALENT_FINDER", companyName="Globex Consulting")
    web.pages[GULP_API] = gulp_details("AGENCY")
    read = posting_reader.read_posting(BROKER_PAGE)
    assert read.posting
    assert (read.posting.company, read.contract_type, read.how) == (
        "Globex Consulting",
        "freelance or contract",
        "GULP's project data",
    )
    assert read.text.startswith("Client location: 12345 Springfield.")
    agency = posting_reader.read_posting(GULP_PAGE).posting
    assert agency
    assert agency.company == "Randstad Professional (GULP)"  # not "GULP Gruppe"
    gone = posting_reader.read_posting(CLIENT_PAGE)
    assert gone.problems == ["GULP's project data couldn't be read"]


# --- The scout -----------------------------------------------------------------------------------


def test_contract_projects_are_marked_in_the_prompt_and_saved_as_contracts(
    db, user, schedule, monkeypatch
):
    project = Posting(
        source="freelancermap",
        company="Acme Brokers GmbH",
        title="Python Backend Developer",
        url=FM_PAGE,
        location="Remote",
        salary="EUR 95 (hour)",
        description="Client location: Springfield, Germany. Build the order service.",
        published_at=now() - timedelta(hours=1),
        remote=True,
        remote_share=100,
        contract=True,
    )
    job = Posting(
        source="Feed",
        company="Globex",
        title="Python Engineer",
        url="https://globex.test/jobs/1",
        published_at=now(),
    )
    monkeypatch.setattr(prompt_builder, "read_feeds", lambda keywords: [project, job])
    monkeypatch.setattr(posting_check, "check_posting", lambda url, boards: "unclear")
    schedule.prompt.feed_keywords = "python"
    found = {
        "company": "Acme Brokers GmbH",
        "title": "Python Backend Developer",
        "url": FM_PAGE,
        "listed_posting": None,
        "remote_rules": "Fully remote",
        "pay": {"low": None, "high": None, "currency": None, "period": None, "notes": None},
        "contract_type": None,
        "posted_on": None,
        "evidence": "Read the posting",
        "matched_skills": ["Python"],
        "missing_requirements": [],
        "seniority_fit": "matches",
        "profile_fit_rationale": "Python",
        "profile_fit": 80,
    }
    answers = []

    def ai(prompt, model):
        answers.append(prompt)
        listed = [json.loads(line) for line in section(prompt).splitlines()]
        found["listed_posting"] = next(
            n for n, p in enumerate(listed, 1) if p.get("kind") == "contract project"
        )
        return Answer(json.dumps({"summary": "Done", "jobs": [found], "rechecks": []}))

    monkeypatch.setitem(worker.RUNNERS, "claude", ai)
    run = new_run(schedule, "manual")
    db.add(run)
    db.commit()
    worker.execute(db, run)

    listed = {p["company"]: p for p in map(json.loads, section(answers[0]).splitlines())}
    assert listed["Acme Brokers GmbH"]["kind"] == "contract project"
    assert "kind" not in listed["Globex"]
    assert '"kind": "contract project" are freelance or contract projects' in answers[0]
    saved = db.scalars(select(Job)).one()
    assert (saved.contract_type, saved.pay_minimum, saved.pay_currency, saved.pay_period) == (
        "freelance or contract",
        95,
        "EUR",
        "hour",
    )


def section(prompt: str) -> str:
    return prompt.split("<new_postings>")[1].split("</new_postings>")[0].strip()
