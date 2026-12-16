import re

import pytest

from app.links import _job_page, clean_link, link_key
from app.sources import web_link
from app.time_limits import time_limit

ID = "7c9e6679-7425-40de-944b-e07fc1f90ae7"


@pytest.mark.parametrize(
    "links",
    [
        [
            "https://www.bakery.test/jobs/48213-head-baker",
            "http://bakery.test/Jobs/48213-Head-Baker/?utm_source=news&id=77",
            "https://bakery.test/jobs/48213-head-baker/apply#form",
        ],
        [  # only the query says which posting
            "https://bakery.test/careers?gh_jid=90210&gh_src=abc1",
            "https://bakery.test/careers/?ref=friend5&gh_jid=90210",
        ],
        [
            f"https://jobs.lever.co/bakery/{ID}",
            f"https://jobs.lever.co/Bakery/{ID.upper()}/apply?lever-source=LinkedIn",
        ],
        [
            "https://boards.greenhouse.io/bakery/jobs/90210",
            "https://job-boards.greenhouse.io/bakery/jobs/90210?gh_jid=90210",
            "https://boards.greenhouse.io/embed/job_app?for=bakery&token=90210",
        ],
    ],
)
def test_links_to_one_posting_match(links):
    keys = {link_key(link) for link in links}
    assert len(keys) == 1
    assert None not in keys


@pytest.mark.parametrize(
    "link",
    [
        "https://bakery.test/careers/senior-pastry-engineer",
        "https://bakery.test/en/jobs/Oven-Consultant/",
        "https://bakery.test/careers/kitchen/technical-program-manager",
        "https://bakery.test/jobs/head-of-buns.html",
        "https://careers.bakery.test/o/staff-data-engineer-remote",
        "https://careers.bakery.test/recipe-developer",
    ],
)
def test_a_job_title_can_name_the_posting(link):
    assert link_key(link)
    assert link_key(link) == link_key(f"{link}?utm_source=news&id=77")


def test_different_postings_never_match():
    links = [
        "https://bakery.test/jobs/48213",
        "https://bakery.test/jobs/48214",
        "https://bakery.test/jobs/view.php?id=12",
        "https://bakery.test/jobs/view.php?id=13",
        "https://host.test/career?company=bakery&career_job_req_id=12",
        "https://host.test/career?company=brewery&career_job_req_id=12",
        f"https://hr.test/jobboard/{ID}/OpportunityDetail?opportunityId=a1",
        f"https://hr.test/jobboard/{ID}/OpportunityDetail?opportunityId=a2",
    ]
    assert len({link_key(link) for link in links} - {None}) == len(links)


@pytest.mark.parametrize(
    "link",
    [
        None,
        "",
        "bakery.test/jobs/48213",
        "mailto:jobs@bakery.test?job=48213",
        "http://[broken/jobs/48213",
        "https://bakery.test/careers?utm_id=48213",
        "https://bakery.test/careers/bakers-2026",
        "https://bakery.test/careers/departments/48213",
        "https://bakery.test/careers/engineering",
        "https://bakery.test/careers/open-positions",
        "https://bakery.test/careers/life-at-bakery",
        "https://bakery.test/careers/benefits",
        "https://bakery.test/careers/head-office",
        "https://bakery.test/careers/executive-team",
        "https://bakery.test/careers/meet-our-lead-engineer",
        "https://bakery.test/jobs/remote",
        "https://bakery.test/jobs/data-engineer-jobs",
        "https://bakery.test/blog/hiring-an-engineer",
        "https://careers.bakery.test/en",
        "https://bakery.test/jobs/search?q=baker&location=10115",
        "https://bakery.test/signup?job_id=48213",
        "https://bakery.notion.site/Careers-7c9e6679742540de944be07fc1f90ae7",
        "https://forum.test/item?id=48213",  # a thread where many companies post
        "https://jobs.lever.co/bakery2048",
        f"https://jobs.ashbyhq.com/bakery?departmentId={ID}",
        f"https://hr.test/jobboard/{ID}/?page=2",
    ],
)
def test_links_several_postings_could_share_have_no_key(link):
    assert link_key(link) is None


@pytest.mark.parametrize(
    ("link", "clean"),
    [
        (
            "https://bakery.test/jobs/48213?utm_source=chatgpt.com&UTM_Medium=email",
            "https://bakery.test/jobs/48213",
        ),
        (
            "https://bakery.test/careers?gh_jid=90210&gh_src=abc1&gclid=x7",
            "https://bakery.test/careers?gh_jid=90210",
        ),
        (
            f"https://jobs.lever.co/bakery/{ID}?lever-source%5B%5D=LinkedIn&lever-origin=applied",
            f"https://jobs.lever.co/bakery/{ID}",
        ),
        (
            "https://bakery.test/jobs/48213?q=a%20b+c&fbclid=a1&lang=en#apply",
            "https://bakery.test/jobs/48213?q=a%20b+c&lang=en#apply",
        ),
        (
            "https://bakery.test/jobs/48213?ref=newsletter&source=LinkedIn",
            "https://bakery.test/jobs/48213",
        ),
        # Some sites name the job's reference this way, so a number stays.
        ("https://bakery.test/job.aspx?ref=4521&src=feed", "https://bakery.test/job.aspx?ref=4521"),
        ("https://bakery.test/jobs?q=bread&page=2", "https://bakery.test/jobs?q=bread&page=2"),
        ("mailto:jobs@bakery.test?utm_source=x", "mailto:jobs@bakery.test?utm_source=x"),
        (None, None),
    ],
)
def test_tracking_parameters_are_removed(link, clean):
    assert clean_link(link) == clean
    assert link_key(link) == link_key(clean)


@pytest.mark.parametrize(
    "link", ["https://jobs..bakery.test/1", "https://.bakery.test/1", f"https://{'a' * 64}.test/1"]
)
def test_a_name_that_cannot_be_looked_up_is_not_a_web_link(link):
    assert web_link(link) is None
    assert clean_link(link) == link


@pytest.mark.parametrize(
    "part",
    ["jobs", "careers", "open-positions", "job-details.aspx", "o", "about", "", "Jobs", "job1",
     "team", "roles.html", "-job-", "oo", "vacancies_2026", "rolex"],
)  # fmt: skip
def test_job_pages_are_found_as_they_always_have(part):
    # Saved link keys were made with this pattern, so they must still match.
    before = re.compile(
        r"[a-z._-]*(?:career|job|opening|opportunit|position|posting|requisition|role|vacanc)"
        r"[a-z._-]*|o"
    )
    assert _job_page(part) == (before.fullmatch(part) is not None)


def test_a_long_link_is_quick():
    part = "job-" * 50_000 + "!"
    with time_limit(2, TimeoutError("link_key took too long")):
        assert link_key(f"https://acme.test/{part}/{part}") is None
