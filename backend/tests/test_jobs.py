import http.server
import socket
import threading
import time
from contextlib import suppress
from datetime import UTC, datetime

import pytest

from app.jobs import add_event, find_job, mark_posting, new_job, record_check
from app.models import Job
from app.sources import posting_check
from app.sources.posting_check import UnsafeUrl, check_page, fetch_public_page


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


def test_links_are_saved_without_tracking(db, user):
    job = make_job(db, user, url="https://acme.test/jobs/12345?utm_source=chatgpt.com")
    job.source_url = "https://feed.test/jobs/12345?ref=api&id=9"
    db.commit()
    db.refresh(job)
    assert (job.url, job.source_url) == (
        "https://acme.test/jobs/12345",
        "https://feed.test/jobs/12345?id=9",
    )


@pytest.mark.parametrize("url", ["https://jobs..acme.test/1", f"https://{'a' * 64}.acme.test/1"])
def test_a_link_whose_name_cannot_be_looked_up_is_unclear(url):
    assert check_page(url) == "unclear"


def test_a_name_that_changes_its_answer_cannot_reach_private_addresses(monkeypatch):
    """A name can answer with a public address to the check and a private one to the connection."""
    requests = []

    class Page(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"<p>A job</p>" * 100)

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    answers = iter(["93.184.216.34"])

    def lookup(host, port, *args, **kwargs):
        address = next(answers, "127.0.0.1")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port or 0))]

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    try:
        with pytest.raises(UnsafeUrl):
            fetch_public_page(f"http://jobs.acme.test:{server.server_port}/12345")
    finally:
        server.shutdown()
        server.server_close()
    assert requests == []


def test_a_page_that_trickles_in_is_given_up_on(monkeypatch):
    """httpx's timeout restarts with every byte, so this page would take 30 seconds."""

    class Trickle(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", "100")
            self.end_headers()
            with suppress(OSError):  # the check hangs up
                for _ in range(100):
                    self.wfile.write(b"x")
                    self.wfile.flush()
                    time.sleep(0.3)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Trickle)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(posting_check, "FETCH_SECONDS", 1)
    # Local addresses are refused, so the address checks are switched off for this test.
    monkeypatch.setattr(posting_check, "_require_public", lambda url: None)
    monkeypatch.setattr(posting_check, "_require_public_peer", lambda event, info: None)
    started = time.monotonic()
    try:
        assert check_page(f"http://127.0.0.1:{server.server_port}/jobs/12345") == "unclear"
    finally:
        server.shutdown()
        server.server_close()
    assert time.monotonic() - started < 3
