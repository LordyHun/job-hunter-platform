from datetime import UTC, datetime

import pytest

from app.jobs import add_event, find_job, mark_posting, new_job, record_check
from app.models import Job
from app.sources.posting_check import UnsafeUrl, fetch_public_page


def make_job(db, user, company="Acme", title="Engineer", url="https://acme.test/jobs/12345") -> Job:
    job = new_job(user.id, company, title, url, source="test", details={})
    db.add(job)
    db.commit()
    return job


def test_matching_needs_the_same_company(db, user):
    job = make_job(db, user)
    assert find_job(db, user.id, "ACME Inc", "Staff Engineer", job.url) is job  # reworded title
    assert find_job(db, user.id, "Acme", "Engineer", "https://acme.test/jobs/99999") is job
    assert find_job(db, user.id, "Other", "Engineer", job.url) is None  # wrong company's link


def test_removed_only_after_two_checks_in_a_row(db, user):
    job = make_job(db, user)
    record_check(job, "removed", "posting check")
    record_check(job, "open", "posting check")
    record_check(job, "removed", "posting check")
    assert job.posting_status == "open"
    record_check(job, "removed", "posting check")
    assert job.posting_status == "removed"
    assert [e.type for e in job.events] == ["posting_removed"]
    record_check(job, "open", "scout")
    assert [e.type for e in job.events] == ["posting_removed", "posting_reopened"]


def test_a_posting_you_removed_stays_removed_until_you_reopen_it(db, user):
    job = make_job(db, user)
    mark_posting(job, "removed", "The company has shut down")
    mark_posting(job, "removed")
    record_check(job, "open", "posting check")
    assert (job.posting_status, job.removed_by_user) == ("removed", True)
    mark_posting(job, "open")
    record_check(job, "removed", "posting check")
    assert (job.posting_status, job.failed_checks) == ("open", 1)  # checked as usual again
    assert [(e.type, e.actor) for e in job.events] == [
        ("posting_removed", "you"),
        ("posting_reopened", "you"),
    ]
    assert job.events[0].note == "The company has shut down"


def test_latest_status_event_wins_even_when_added_out_of_order(db, user):
    job = make_job(db, user)
    add_event(job, "rejected", "you", datetime(2026, 5, 2, tzinfo=UTC))
    add_event(job, "applied", "you", datetime(2026, 5, 1, tzinfo=UTC))
    add_event(job, "note", "you")
    assert job.application_status == "rejected"


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "http://192.168.1.1/",
        "http://100.64.0.1/",
        "http://[::1]/",
        "file:///x",
    ],
)
def test_posting_checks_never_reach_private_addresses(url):
    with pytest.raises(UnsafeUrl):
        fetch_public_page(url)
