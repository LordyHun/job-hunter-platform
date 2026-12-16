"""The questions on a posting's application form. They can say what the posting doesn't, such as
that contractors aren't hired. Read for one saved job at a time, never for a whole board."""

import logging
import re
from collections.abc import Callable, Iterator
from urllib.parse import quote

import httpx

from app.sources import get_json, plain_text, post_json
from app.sources.career_boards import posting_from_url

log = logging.getLogger(__name__)

FORM_LENGTH = 5_000
# The key in a job's details for what its form says about how you'd be hired.
DETAIL = "Application form"

# Ashby's job board API leaves the form out, so this asks what its own application page asks.
# Its robots.txt disallows /api/, which is one more reason to ask only once for each saved job.
ASHBY = "https://jobs.ashbyhq.com/api/non-user-graphql?op=ApiJobPosting"
ASHBY_QUERY = """\
query ApiJobPosting($organizationHostedJobsPageName: String!, $jobPostingId: String!) {
  jobPosting(
    organizationHostedJobsPageName: $organizationHostedJobsPageName
    jobPostingId: $jobPostingId
  ) {
    applicationForm { sections { descriptionHtml fieldEntries { field descriptionHtml } } }
  }
}"""
GREENHOUSE = "https://boards-api.greenhouse.io/v1/boards/{}/jobs/{}?questions=true"

# Words about how you'd be hired. A federal contractor is the company itself.
HIRING = re.compile(
    r"\b(?:b2b|(?<!federal )(?<!government )contractors?|contracting|contract basis|freelanc\w+"
    r"|self-employed|sole traders?|employer of record|eor|direct(?:ly)? employ\w*"
    r"|permanent employ\w*|(?:independent|permanent|fixed-term) contracts?)\b",
    re.IGNORECASE,
)


def _ashby(slug: str, posting_id: str) -> Iterator[object]:
    variables = {"organizationHostedJobsPageName": slug, "jobPostingId": posting_id}
    body = {"operationName": "ApiJobPosting", "variables": variables, "query": ASHBY_QUERY}
    for section in post_json(ASHBY, body)["data"]["jobPosting"]["applicationForm"]["sections"]:
        yield section.get("descriptionHtml")
        for entry in section["fieldEntries"]:
            yield entry["field"].get("title")
            yield entry.get("descriptionHtml")


def _greenhouse(slug: str, posting_id: str) -> Iterator[object]:
    job = get_json(GREENHOUSE.format(quote(slug, safe=""), posting_id))
    for question in [*(job.get("questions") or []), *(job.get("location_questions") or [])]:
        yield question.get("label")
        yield question.get("description")


FORMS: dict[str, Callable[[str, str], Iterator[object]]] = {
    "ashby": _ashby,
    "greenhouse": _greenhouse,
}


def read_form(url: str | None) -> str:
    """The form's questions and the notes under them, one per line. Empty for a link to anything
    but a posting on one of these boards, and when the form can't be read."""
    posting = posting_from_url(url)
    if not posting or not (reader := FORMS.get(posting[0])):
        return ""
    try:
        lines = [plain_text(line) for line in reader(*posting[1:])]
    except (httpx.HTTPError, AttributeError, KeyError, TypeError, ValueError) as e:
        log.warning("Could not read the application form of %s: %r", url, e)
        return ""
    return "\n".join(dict.fromkeys(filter(None, lines)))[:FORM_LENGTH]


def hiring_terms(form: str) -> str:
    """What the form says about how you'd be hired, in its own words. Its questions are left out:
    "Have you worked here as a contractor?" says nothing about this role."""
    sentences = re.split(r"(?<=[.!?])\s+|\n", form)
    return " ".join(s for s in sentences if HIRING.search(s) and not s.endswith("?"))
