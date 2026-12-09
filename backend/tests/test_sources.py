from datetime import UTC, datetime
from types import SimpleNamespace

import httpx
import pytest

from app.sources import feeds, plain_text
from app.sources.career_boards import board_from_url, posting_from_url, read_board, work_mode
from app.sources.closed_notice import says_closed

ID = "7c9e6679-7425-40de-944b-e07fc1f90ae7"
NOON = datetime(2026, 5, 1, 12, tzinfo=UTC)


@pytest.fixture
def web(monkeypatch):
    """Answers requests from `pages`, by the start of the address. The rest get a 404."""

    web = SimpleNamespace(pages={}, requests=[])

    def get(url, **_):
        web.requests.append(url)
        answer = next((web.pages[start] for start in web.pages if url.startswith(start)), None)
        if isinstance(answer, Exception):
            raise answer
        status = 404 if answer is None else 200
        request = httpx.Request("GET", url)
        if isinstance(answer, bytes):  # XML, such as an RSS feed
            return httpx.Response(status, content=answer, request=request)
        return httpx.Response(status, json=answer, request=request)

    monkeypatch.setattr(httpx, "get", get)
    # GULP's search: the keyword is in the body, and is added to the address here.
    monkeypatch.setattr(httpx, "post", lambda url, json, **_: get(f"{url}?query={json['query']}"))
    monkeypatch.setattr(feeds, "_answers", {})
    return web


def test_plain_text():
    page = "<style>p {}</style><p>Bread &amp; <b>b</b>uns</p><p>Daily</p><script>'<p>no'</script>"
    assert plain_text(page) == "Bread & buns Daily"
    assert plain_text("&lt;p&gt;Bread &amp;amp; buns&lt;/p&gt;") == "Bread & buns"
    assert plain_text(None) == ""


@pytest.mark.parametrize(
    ("link", "board", "posting_id"),
    [
        (f"https://jobs.ashbyhq.com/Big%20Bakery/{ID}/application", ("ashby", "Big Bakery"), ID),
        (
            "https://job-boards.eu.greenhouse.io/bakery/jobs/90210",
            ("greenhouse", "bakery"),
            "90210",
        ),
        ("https://boards.greenhouse.io/embed/job_board?for=bakery", ("greenhouse", "bakery"), None),
        (f"https://jobs.eu.lever.co/bakery/{ID}?x=1", ("lever", "bakery"), ID),
        ("https://jobs.lever.co/bakery?team=Ovens", ("lever", "bakery"), None),
        ("https://apply.workable.com/bakery/j/A1B2C3D4E5/", ("workable", "bakery"), "A1B2C3D4E5"),
        ("https://bakery.jobs.personio.de/job/90210?display=en", ("personio", "bakery"), "90210"),
        ("https://big-bakery.jobs.personio.com/", ("personio", "big-bakery"), None),
        (
            "https://bakery.teamtailor.com/jobs/90210-head-baker/applications/new",
            ("teamtailor", "bakery"),
            "90210",
        ),
        ("https://bakery.teamtailor.com/jobs", ("teamtailor", "bakery"), None),
        ("https://bakery.teamtailor.com/jobs/90210x", ("teamtailor", "bakery"), None),
        ("https://www.teamtailor.com/en/", None, None),
        ("https://bakery.na.teamtailor.com/jobs/90210", None, None),
        ("https://apply.workable.com/j/A1B2C3D4E5", None, None),
        ("https://bakery.test/jobs/90210", None, None),
        ("http://[broken", None, None),
        (None, None, None),
    ],
)
def test_board_links(link, board, posting_id):
    assert board_from_url(link) == board
    assert posting_from_url(link) == ((*board, posting_id) if posting_id else None)


BOARDS = {
    "ashby": {
        "jobs": [
            {
                "id": ID,
                "title": " Baker ",
                "jobUrl": f"https://jobs.ashbyhq.com/bakery/{ID}",
                "location": "Athens",
                "secondaryLocations": [{"location": "Lisbon"}],
                "workplaceType": "Remote",
                "descriptionHtml": "<p>Knead dough</p>",
                "publishedAt": "2026-05-01T14:00:00+02:00",
                "compensation": {"scrapeableCompensationSalarySummary": "€30K - €40K"},
            }
        ]
    },
    "greenhouse": {
        "jobs": [
            {
                "id": 90210,
                "internal_job_id": 5,
                "title": "Baker",
                "absolute_url": "https://job-boards.greenhouse.io/bakery/jobs/90210",
                "location": {"name": "Athens; Lisbon; Remote"},
                "content": "&lt;p&gt;Knead dough&lt;/p&gt;",
                "first_published": "2026-05-01T08:00:00-04:00",
                "updated_at": "2026-06-01T08:00:00-04:00",
                "pay_input_ranges": [
                    {"min_cents": 3000000, "max_cents": 4000000, "currency_type": "EUR"}
                ],
            }
        ]
    },
    "lever": [
        {
            "id": ID,
            "text": "Baker",
            "hostedUrl": f"https://jobs.lever.co/bakery/{ID}",
            "categories": {"location": "Athens", "allLocations": ["Athens", "Lisbon"]},
            "workplaceType": "remote",
            "description": "<div>Knead</div>",
            "lists": [{"text": "", "content": "<li>dough</li>"}],
            "createdAt": NOON.timestamp() * 1000,
            "salaryRange": {"min": 30000, "max": 40000, "currency": "EUR"},
        }
    ],
    "workable": {
        "jobs": [
            {
                "shortcode": "A1B2C3D4E5",
                "title": "Baker",
                "url": "https://apply.workable.com/j/A1B2C3D4E5",
                "locations": [{"city": "Athens"}, {"city": "Lisbon"}],
                "telecommuting": True,
                "description": "<p>Knead dough</p>",
                "published_on": "2026-05-01",
            }
        ]
    },
}


BOARDS["personio"] = b"""<?xml version="1.0" encoding="UTF-8"?>
<workzag-jobs>
  <position>
    <id>90210</id>
    <office>Athens</office>
    <additionalOffices><office>Lisbon</office><office>Remote</office></additionalOffices>
    <name>Baker</name>
    <jobDescriptions>
      <jobDescription><name>Knead</name><value>&lt;p&gt;dough&lt;/p&gt;</value></jobDescription>
    </jobDescriptions>
    <createdAt>2026-05-01T12:00:00+00:00</createdAt>
  </position>
</workzag-jobs>"""
BOARDS["teamtailor"] = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:tt="https://teamtailor.com/locations">
  <channel>
    <title>Bakery jobs</title>
    <item>
      <title>Baker</title>
      <description>&lt;p&gt;Knead dough&lt;/p&gt;</description>
      <pubDate>Fri, 01 May 2026 14:00:00 +0200</pubDate>
      <link>https://careers.bakery.test/jobs/90210-baker</link>
      <remoteStatus>fully</remoteStatus>
      <tt:locations>
        <tt:location><tt:name>Athens</tt:name><tt:city>Athens</tt:city></tt:location>
        <tt:location><tt:name>Lisbon</tt:name></tt:location>
      </tt:locations>
    </item>
  </channel>
</rss>"""


@pytest.mark.parametrize("kind", BOARDS)
def test_reads_boards(web, kind):
    web.pages["https://"] = BOARDS[kind]
    [role] = read_board(kind, "bakery", "Bakery")
    assert (role.source, role.company, role.title) == ("Bakery careers", "Bakery", "Baker")
    assert (role.location, role.description) == ("Athens; Lisbon; Remote", "Knead dough")
    assert role.published_at
    assert role.published_at.date() == NOON.date()
    assert role.published_at.tzinfo
    assert posting_from_url(role.url) == (kind, "bakery", role.board_id)
    if kind in ("ashby", "greenhouse", "lever"):  # the others publish no pay
        assert role.salary in ("€30K - €40K", "EUR 30,000 - 40,000")
    # Ashby, Lever and Teamtailor say how remote a role is in a field of its own.
    assert role.work_mode == ("remote" if kind in ("ashby", "lever", "teamtailor") else "")


@pytest.mark.parametrize(
    ("value", "mode"),
    [("Hybrid", "hybrid"), ("OnSite", "onsite"), ("on-site", "onsite"), ("none", "onsite"),
     ("unspecified", ""), ("temporary", ""), (None, "")],
)  # fmt: skip
def test_work_modes(value, mode):
    assert work_mode(value) == mode


def test_personio_postings_in_english_or_the_default_language(web):
    def feed(*positions: tuple[int, str]) -> bytes:
        return "<workzag-jobs>{}</workzag-jobs>".format(
            "".join(
                f"<position><id>{id}</id><name>{name}</name><jobDescriptions>"
                + (f"<jobDescription><name>{name}</name></jobDescription>" if name else "")
                + "</jobDescriptions></position>"
                for id, name in positions
            )
        ).encode()

    web.pages["https://bakery.jobs.personio.de/xml?language=en"] = feed((1, "Baker"), (2, ""))
    web.pages["https://bakery.jobs.personio.de/xml"] = feed((1, ""), (2, "Bäcker"))
    english, german = read_board("personio", "bakery")
    assert (english.title, english.description) == ("Baker", "Baker")
    assert (german.title, german.description) == ("Bäcker", "Bäcker")


def test_eu_lever_boards_are_on_another_server(web):
    web.pages["https://api.eu.lever.co/"] = BOARDS["lever"]
    assert len(read_board("lever", "bakery")) == 1


@pytest.mark.parametrize("answer", [None, {}, {"jobs": None}, {"jobs": [None]}, "busy"])
def test_unreadable_boards_raise_expected_errors(web, answer):
    web.pages["https://"] = answer
    with pytest.raises((httpx.HTTPError, KeyError, ValueError)):
        read_board("ashby", "bakery")


@pytest.mark.parametrize(
    ("kind", "answer"),
    [
        ("personio", b"<html><p>Down for maintenance"),
        ("personio", b"<jobs><position><id>x</id><name>Baker</name></position></jobs>"),
        ("teamtailor", b"<rss><channel><item><title>Baker</title></item></channel></rss>"),
        ("teamtailor", b"<rss><item><title>Baker</title><link>/about</link></item></rss>"),
        # An entity that would grow to a gigabyte, which expat refuses.
        (
            "teamtailor",
            b'<!DOCTYPE r [<!ENTITY a "aaaaaaaaaa">'
            + b"".join(
                f'<!ENTITY {chr(98 + i)} "{("&" + chr(97 + i) + ";") * 10}">'.encode()
                for i in range(8)
            )
            + b"]><rss><item><title>&i;</title><link>/jobs/1</link></item></rss>",
        ),
    ],
)
def test_unreadable_xml_boards_raise_expected_errors(web, kind, answer):
    web.pages["https://"] = answer
    with pytest.raises((httpx.HTTPError, KeyError, ValueError)):
        read_board(kind, "bakery")


def test_feeds_survive_failures_and_ask_once(web):
    web.pages = {
        "https://remoteok.com/": httpx.ConnectTimeout("too slow"),
        "https://remotive.com/": {
            "jobs": [
                None,
                {"title": "No link", "company_name": "Bakery"},
                {
                    "title": "Baker",
                    "company_name": "Bakery",
                    "url": "https://remotive.com/remote-jobs/food/baker-90210",
                    "publication_date": "2026-05-01T12:00:00",
                },
            ]
        },
        "https://himalayas.app/": {"jobs": None},
        "https://jobicy.com/": {
            "jobs": [
                {
                    "jobTitle": "Bread &amp; Bun Baker",
                    "companyName": "Bakery",
                    "url": "https://jobicy.com/jobs/90210-baker",
                    "salaryMin": 30000,
                    "salaryMax": 40000,
                    "salaryCurrency": "EUR",
                    "salaryPeriod": "yearly",
                }
            ]
        },
    }
    for _ in range(2):
        remotive, jobicy = feeds.read_feeds(["baker", "pastry chef", "c#", "ignored"])
        assert (remotive.source, remotive.published_at) == ("Remotive", NOON)
        assert (jobicy.title, jobicy.salary) == (
            "Bread & Bun Baker",
            "EUR 30,000 - 40,000 (yearly)",
        )
    assert len(web.requests) == len(set(web.requests)) == 20
    assert not any("ignored" in address for address in web.requests)


def test_feeds_are_asked_again_after_six_hours(web, monkeypatch):
    for hours, requests in [(1, 10), (6.9, 10), (7.1, 20)]:
        monkeypatch.setattr(feeds.time, "monotonic", lambda hours=hours: hours * 3600)
        feeds.read_feeds(["baker"])
        assert len(web.requests) == requests


@pytest.mark.parametrize(
    "text",
    [
        "Sorry, this position has been filled.",
        "The job you’re looking for is no longer available",  # noqa: RUF001
        "Head Baker Athens No longer accepting applications Similar roles",
        "We are no longer taking applicants for this role.",
        "Applications for this role are now closed.",
        "This posting has expired",
        "Job closed Head Baker",
    ],
)
def test_closed_notices(text):
    assert says_closed(text)


@pytest.mark.parametrize(
    "text",
    [
        "Applications close on 5 January. The role will be closed after that.",
        "Open until the position has been filled.",
        "If this job is no longer available, try our other roles.",
        "In this role, closed-loop control keeps the ovens at temperature.",
        "You'll no longer need to commute.",
        "We are not accepting applications from agencies.",
        "A role filled with variety",
    ],
)
def test_open_postings_with_similar_words(text):
    assert not says_closed(text)


def test_reads_the_newer_feeds(web):
    def rss(*items: str) -> bytes:
        return f"<rss><channel><title>Jobs</title>{''.join(items)}</channel></rss>".encode()

    hiring = {"objectID": "500", "title": "Ask HN: Who is hiring? (May 2026)"}
    web.pages = {
        "https://weworkremotely.com/categories/remote-back-end": rss(
            "<item><title>Bakery: Head Baker</title><region>Europe Only</region>"
            "<description>&lt;p&gt;Knead dough&lt;/p&gt;</description>"
            "<pubDate>Fri, 01 May 2026 12:00:00 +0000</pubDate>"
            "<link>https://weworkremotely.com/remote-jobs/bakery-head-baker</link></item>",
            "<item><title>No company here</title><link>https://weworkremotely.com/x</link></item>",
        ),
        "https://www.workingnomads.com/": [
            {
                "url": "https://www.workingnomads.com/job/go/90210/",
                "title": "Pastry Baker",
                "company_name": "Bakery",
                "location": "Europe",
                "description": "<p>Knead dough</p>",
                "pub_date": "2026-05-01T08:00:00-04:00",
            }
        ],
        "https://hn.algolia.com/api/v1/search_by_date?tags=story": {
            "hits": [
                {"objectID": "499", "title": "Ask HN: Who wants to be hired? (May 2026)"},
                hiring,
            ]
        },
        "https://hn.algolia.com/api/v1/search_by_date?tags=comment,story_500": {
            "hits": [
                {
                    "objectID": "501",
                    "parent_id": 500,
                    "comment_text": "Bakery | Night Baker | Remote (EU) | Full-time<p>Knead dough",
                    "created_at": "2026-05-01T12:00:00Z",
                },
                {
                    "objectID": "502",
                    "parent_id": 501,
                    "comment_text": "Bakery | Is this still open?",
                    "created_at": "2026-05-01T12:00:00Z",
                },
                {
                    "objectID": "503",
                    "parent_id": 500,
                    "comment_text": "We bake bread, and we are hiring!",
                    "created_at": "2026-05-01T12:00:00Z",
                },
            ]
        },
    }
    found = {p.source: p for p in feeds.read_feeds(["baker"])}
    wwr, nomads, hacker_news = (
        found[source] for source in ("We Work Remotely", "Working Nomads", "Hacker News")
    )
    assert (wwr.company, wwr.title, wwr.location) == ("Bakery", "Head Baker", "Europe Only")
    assert (wwr.description, wwr.published_at) == ("Knead dough", NOON)
    assert (nomads.company, nomads.title, nomads.published_at) == ("Bakery", "Pastry Baker", NOON)
    assert (hacker_news.company, hacker_news.title) == ("Bakery", "Night Baker")
    assert (hacker_news.location, hacker_news.published_at) == ("Remote (EU)", NOON)
    assert hacker_news.url == "https://news.ycombinator.com/item?id=501"
    assert hacker_news.description == "Bakery | Night Baker | Remote (EU) | Full-time Knead dough"
    # Skipped: the entry without a company, the reply and the comment that isn't an ad.
    assert len(feeds.read_feeds(["baker"])) == 3
