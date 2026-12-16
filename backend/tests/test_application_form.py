"""What application forms say about how you'd be hired, and facts without what isn't known."""

import httpx
import pytest

from app.facts import stated
from app.sources import application_form
from app.sources.application_form import hiring_terms, read_form

ID = "0b6f7c62-3a43-4c5e-9d8e-2f1a5b7c9d10"
POSTING = f"https://jobs.ashbyhq.com/Acme%20Labs/{ID}"
TERMS = "This is a direct employment role. We don't offer B2B contracts."
ASHBY_TEXT = """\
Full Name
Have you worked here as a contractor?
Right to work
This is a direct employment role. Please confirm that suits you.
We don't offer B2B contracts."""


def ashby_form() -> dict:
    def entry(title: str, note: str | None = None) -> dict:
        return {"field": {"title": title, "type": "Boolean"}, "descriptionHtml": note}

    sections = [
        {
            "descriptionHtml": None,
            "fieldEntries": [
                entry("Full Name", "<p></p>"),
                entry("Have you worked here as a contractor?"),
            ],
        },
        {
            "descriptionHtml": "<p>Right to work</p>",
            "fieldEntries": [
                entry(
                    "This is a direct employment role.  Please confirm that suits you.",
                    "<p>We don't offer <b>B2B</b> contracts. </p>",
                )
            ],
        },
    ]
    return {"data": {"jobPosting": {"applicationForm": {"sections": sections}}}}


@pytest.fixture
def asked(monkeypatch) -> list:
    """What was asked of Ashby, which answers with the made-up form."""
    asked = []

    def post(url, json, **_):
        asked.append((url, json["variables"]))
        return httpx.Response(200, json=ashby_form(), request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", post)
    return asked


def test_reads_an_ashby_form(asked):
    form = read_form(POSTING)
    assert form == ASHBY_TEXT
    assert hiring_terms(form) == TERMS
    variables = {"organizationHostedJobsPageName": "Acme Labs", "jobPostingId": ID}
    assert asked == [(application_form.ASHBY, variables)]


def test_reads_a_greenhouse_form(monkeypatch):
    asked = []
    form = {
        "questions": [
            {"label": "First Name", "description": None},
            {"label": "Notice period", "description": "<p>We can&#39;t hire contractors.</p>"},
        ],
        "location_questions": None,
    }

    def get(url, **_):
        asked.append(url)
        return httpx.Response(200, json=form, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", get)
    text = read_form("https://job-boards.greenhouse.io/acme/jobs/1234567")
    assert text == "First Name\nNotice period\nWe can't hire contractors."
    assert hiring_terms(text) == "We can't hire contractors."
    assert asked == ["https://boards-api.greenhouse.io/v1/boards/acme/jobs/1234567?questions=true"]


@pytest.mark.parametrize(
    "link",
    [
        None,
        "https://acme.test/jobs/1",
        "https://jobs.ashbyhq.com/acme",  # the whole board
        f"https://jobs.lever.co/acme/{ID}",
    ],
)
def test_asks_nothing_for_other_links(asked, link):
    assert read_form(link) == ""
    assert asked == []


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(403),
        httpx.Response(200, text="<html>"),
        httpx.Response(200, json={"errors": [{"message": "Unknown field"}]}),
        httpx.Response(200, json={"data": {"jobPosting": None}}),
        httpx.Response(200, json=[]),
    ],
)
def test_a_form_that_cannot_be_read_is_empty(monkeypatch, answer):
    answer.request = httpx.Request("POST", application_form.ASHBY)
    monkeypatch.setattr(httpx, "post", lambda url, **_: answer)
    assert read_form(POSTING) == ""


@pytest.mark.parametrize(
    ("form", "terms"),
    [
        ("Are you open to a B2B contract?", ""),
        ("Email\nYour current job title", ""),
        ("As a federal contractor, Acme keeps records.", ""),
        ("Freelancers are welcome! Tell us your rate.", "Freelancers are welcome!"),
        ("We hire through an Employer of Record", "We hire through an Employer of Record"),
    ],
)
def test_only_statements_about_hiring_are_kept(form, terms):
    assert hiring_terms(form) == terms


@pytest.mark.parametrize(
    ("value", "kept"),
    [
        (None, None),
        ("", None),
        ("Permanent", "Permanent"),
        ("Full-time employee; B2B contracting from Portugal not specified.", "Full-time employee"),
        ("Employee; listing does not specify contract terms.", "Employee"),
        ("Full-time (employee); contractor option not verified", "Full-time (employee)"),
        ("Full-time, contract type isn't explicitly stated", "Full-time"),
        ("Full-time (contract type unspecified)", "Full-time"),
        (
            "Not stated; implied employee (salary, equity, leave)",
            "Implied employee (salary, equity, leave)",
        ),
        ("Contract terms not stated in the posting", None),
        # What it does say is kept, even when that is a no.
        ("Employee; contractors are not accepted", "Employee; contractors are not accepted"),
        ("Fixed-term, 12 months. Not open to B2B.", "Fixed-term, 12 months. Not open to B2B."),
    ],
)
def test_a_contract_type_only_says_what_is_stated(value, kept):
    assert stated(value) == kept
