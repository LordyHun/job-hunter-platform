import io
from datetime import UTC, date, datetime

import pytest
from PIL import Image
from sqlalchemy import select

from app import companies
from app.jobs import add_event, new_job
from app.models import Company, Job, JobEvent, Notification, Run
from app.scout import worker
from tests.conftest import log_in, make_user

BOARD = "https://jobs.ashbyhq.com/acme"


def _add_job(client, company: str, title: str) -> dict:
    return client.post("/api/jobs", json={"company": company, "title": title}).json()


def test_any_company_can_be_added_by_name_alone(client):
    company = client.post("/api/companies", json={"name": "Acme"}).json()
    assert (company["key"], company["saved"], company["excluded"]) == ("acme", True, False)
    assert company["board_kind"] is None
    [listed] = client.get("/api/companies").json()
    assert listed["name"] == "Acme"


def test_companies_only_on_jobs_are_listed_and_shown(client):
    _add_job(client, "Globex Ltd", "Engineer")
    _add_job(client, "Globex", "Designer")
    client.post("/api/companies", json={"name": "Acme", "board_url": BOARD})
    listed = client.get("/api/companies").json()
    assert [(c["name"], c["saved"], c["jobs"]) for c in listed] == [
        ("Acme", True, 0),
        ("Globex Ltd", False, 2),
    ]
    assert listed[0]["board_url"] == BOARD
    globex = client.get("/api/companies/globex").json()
    assert (globex["id"], globex["stats"]["jobs"]) == (None, 2)
    assert {j["title"] for j in globex["job_list"]} == {"Engineer", "Designer"}
    assert client.get("/api/companies/initech").status_code == 404


def test_every_field_can_be_edited(client):
    _add_job(client, "Acme", "Engineer")
    body = {
        "name": "Acme",
        "board_url": BOARD,
        "website": "acme.test/?utm_source=x",
        "summary": "Rockets for road runners",
        "headquarters": "Lisbon",
        "size": "51-200",
        "notes": "Met them at a meetup",
        "rating": 4.14,
        "review_count": 120,
        "rating_checked_on": "2026-12-09",
        "rating_note": "Glassdoor, looked up by hand",
    }
    company = client.put("/api/companies/acme", json=body).json()
    assert company["saved"] is True
    assert company["website"] == "https://acme.test/"
    assert (company["rating"], company["review_count"]) == (4.1, 120)
    assert (company["board_kind"], company["headquarters"]) == ("ashby", "Lisbon")
    # Editing sets every field, so a cleared one is cleared.
    company = client.put("/api/companies/acme", json={"name": "Acme"}).json()
    assert (company["website"], company["rating"], company["board_kind"]) == (None, None, None)
    assert client.put("/api/companies/acme", json={"name": "Acme", "rating": 6}).status_code == 422
    bad_board = {"name": "Acme", "board_url": "https://acme.test/careers"}
    assert client.put("/api/companies/acme", json=bad_board).status_code == 422
    bad_site = {"name": "Acme", "website": "ftp://acme.test"}
    assert client.put("/api/companies/acme", json=bad_site).status_code == 422


def test_adding_by_name_changes_only_the_fields_given(client):
    client.post("/api/companies", json={"name": "Acme", "board_url": BOARD, "summary": "Rockets"})
    company = client.post("/api/companies", json={"name": "ACME Inc", "excluded": True}).json()
    assert (company["name"], company["board_kind"], company["summary"]) == (
        "Acme",
        "ashby",
        "Rockets",
    )
    assert company["excluded"] is True


def test_renaming_moves_the_jobs(db, client):
    job = _add_job(client, "Acme", "Engineer")
    company = client.put("/api/companies/acme", json={"name": "Acme Rockets"}).json()
    assert (company["key"], company["stats"]["jobs"]) == ("acmerockets", 1)
    assert client.get(f"/api/jobs/{job['id']}").json()["company"] == "Acme Rockets"
    assert client.get("/api/companies/acme").status_code == 404
    # The same name with a legal form is the same company, and its jobs keep their spelling.
    company = client.put("/api/companies/acmerockets", json={"name": "Acme Rockets Ltd"}).json()
    assert (company["key"], company["name"]) == ("acmerockets", "Acme Rockets Ltd")


def test_renaming_never_merges(client):
    _add_job(client, "Acme", "Engineer")
    _add_job(client, "Globex", "Engineer")
    client.post("/api/companies", json={"name": "Initech"})
    taken = client.put("/api/companies/acme", json={"name": "Initech"})
    assert taken.status_code == 409
    clash = client.put("/api/companies/acme", json={"name": "Globex"})
    assert (clash.status_code, clash.json()["detail"]) == (
        409,
        "Both names have a job titled like “engineer”",
    )
    assert client.get("/api/companies/acme").json()["stats"]["jobs"] == 1


def test_deleting_keeps_or_deletes_the_jobs(db, client):
    job = _add_job(client, "Acme", "Engineer")
    client.put("/api/companies/acme", json={"name": "Acme", "summary": "Rockets"})
    assert client.delete("/api/companies/acme").status_code == 204
    company = client.get("/api/companies/acme").json()
    assert (company["saved"], company["summary"], company["stats"]["jobs"]) == (False, None, 1)
    assert client.delete("/api/companies/acme?jobs=delete").status_code == 204
    assert client.get(f"/api/jobs/{job['id']}").status_code == 404
    assert db.scalars(select(JobEvent)).all() == []
    assert client.get("/api/companies").json() == []
    assert client.delete("/api/companies/acme").status_code == 404


def test_other_users_companies_are_hidden(db, client):
    _add_job(client, "Acme", "Engineer")
    client.post("/api/companies", json={"name": "Acme", "website": "https://acme.test"})
    make_user(db, "alex")
    other = log_in("alex")
    assert other.get("/api/companies").json() == []
    assert other.get("/api/companies/acme").status_code == 404
    assert other.put("/api/companies/acme", json={"name": "Mine"}).status_code == 404
    assert other.delete("/api/companies/acme?jobs=delete").status_code == 404
    assert other.post("/api/companies/acme/read-website").status_code == 422
    assert client.get("/api/companies/acme").json()["stats"]["jobs"] == 1


def _at(day: int, hour: int = 12) -> datetime:
    return datetime(2026, 11, day, hour, tzinfo=UTC)


def test_statistics_from_the_jobs_and_their_timelines(user):
    def job(title: str, **values) -> Job:
        made = new_job(user.id, "Acme", title, None, source="you", created_at=_at(1), **values)
        add_event(made, "found", "scout", _at(1))
        return made

    gone = job("Gone", posted_on=date(2026, 10, 30), posting_status="removed")
    add_event(gone, "posting_removed", "posting check", _at(20))
    found_gone = job("Found and gone", posting_status="removed")
    add_event(found_gone, "posting_removed", "posting check", _at(11))
    replied = job("Replied")
    add_event(replied, "applied", "you", _at(2, 9))
    add_event(replied, "note", "you", _at(3))
    add_event(replied, "rejected", "you", _at(5, 21))
    waiting = job("Waiting")
    add_event(waiting, "applied", "you", _at(10))
    ghosted = job("Ghosted")
    add_event(ghosted, "applied", "you", _at(3))
    add_event(ghosted, "ghosted", "you", _at(25))
    job("Never applied")

    jobs = [gone, found_gone, replied, waiting, ghosted, job("Open")]
    figures = companies.stats(jobs, today=date(2026, 12, 1))
    assert (figures.jobs, figures.open_postings, figures.removed_postings) == (6, 4, 2)
    assert (figures.days_live_known, figures.days_live_median) == (2, 15.5)  # 21 and 10 days
    assert figures.open_days_median == 30.0
    assert (figures.applications, figures.replies, figures.reply_days_median) == (3, 1, 3.5)
    assert (figures.waiting, figures.ghosted) == (1, 1)


def _png(size=(300, 200), format="PNG") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, "orange").save(out, format=format)
    return out.getvalue()


def test_a_logo_is_always_a_small_png_drawn_by_the_app():
    for format in ("PNG", "JPEG", "GIF", "ICO"):
        logo = Image.open(io.BytesIO(companies.make_logo(_png(format=format))))
        assert logo.format == "PNG"
        assert max(logo.size) <= companies.LOGO_SIZE
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    for bad in (svg, b"<html></html>", b""):
        with pytest.raises(ValueError, match="Not an image"):
            companies.make_logo(bad)
    with pytest.raises(ValueError, match="too large"):
        companies.make_logo(_png(size=(3000, 3000)))


def test_a_home_page_gives_its_description_and_icons_best_first():
    page = """<html><head>
      <link rel="icon" href="/small.png" sizes="16x16">
      <link rel="mask-icon" href="/mask.svg">
      <link rel="icon" href="https://cdn.acme.test/big.png" sizes="192x192">
      <link rel="apple-touch-icon" href="touch.png">
      <meta property="og:description" content="Open Graph text">
      <meta name="description" content="Rockets &amp; anvils for   road runners.">
    </head></html>"""
    summary, icons = companies.read_home_page(page, "https://acme.test/en/")
    assert summary == "Rockets & anvils for road runners."
    assert icons == [
        "https://acme.test/en/touch.png",
        "https://cdn.acme.test/big.png",
        "https://acme.test/small.png",
        "https://acme.test/favicon.ico",
    ]
    assert companies.read_home_page("<p>Hi</p>", "https://acme.test")[0] is None


def test_reading_the_website_fills_in_the_logo_and_an_empty_summary(db, user, client, monkeypatch):
    pages = {
        "https://acme.test/": b'<link rel="icon" href="/logo.svg"><link rel="icon" href="/i.png">'
        b'<meta name="description" content="Rockets for road runners">',
        "https://acme.test/logo.svg": b"<svg></svg>",
        "https://acme.test/i.png": _png(),
    }
    fetched = []

    def fetch(url, max_bytes):
        fetched.append(url)
        if url not in pages:
            return 404, url, b"", None
        return 200, url, pages[url], "utf-8"

    monkeypatch.setattr(companies, "fetch_public", fetch)
    client.post("/api/companies", json={"name": "Acme", "website": "https://acme.test/"})
    assert client.post("/api/companies/initech/read-website").status_code == 422
    company = client.post("/api/companies/acme/read-website").json()
    assert company["reading_website"] is True
    client.post("/api/companies/acme/read-website")  # not queued twice
    [run] = db.scalars(select(Run)).all()
    assert (run.provider, run.trigger, run.url) == ("website", "website", "https://acme.test/")

    worker.execute(db, run)
    assert (run.status, run.summary) == ("succeeded", "Logo saved. Summary taken from the website.")
    assert fetched == [
        "https://acme.test/",
        "https://acme.test/logo.svg",
        "https://acme.test/i.png",
    ]
    company = client.get("/api/companies/acme").json()
    assert (company["has_logo"], company["summary"]) == (True, "Rockets for road runners")
    assert company["reading_website"] is False
    logo = client.get("/api/companies/acme/logo")
    assert logo.headers["content-type"] == "image/png"
    assert logo.headers["content-security-policy"] == "default-src 'none'"
    assert Image.open(io.BytesIO(logo.content)).size == (128, 85)

    # A summary the user wrote stays.
    client.put(
        "/api/companies/acme",
        json={"name": "Acme", "website": "https://acme.test/", "summary": "Mine"},
    )
    client.post("/api/companies/acme/read-website")
    run = db.scalars(select(Run).order_by(Run.id.desc())).first()
    assert run
    worker.execute(db, run)
    assert client.get("/api/companies/acme").json()["summary"] == "Mine"


def test_a_failed_website_read_is_told(db, user, client, monkeypatch):
    monkeypatch.setattr(companies, "fetch_public", lambda url, _: (500, url, b"", None))
    client.post("/api/companies", json={"name": "Acme", "website": "https://acme.test"})
    client.post("/api/companies/acme/read-website")
    run = db.scalar(select(Run))
    assert run
    worker.execute(db, run)
    assert (run.status, run.error) == ("failed", "The website answered 500")
    notification = db.scalar(select(Notification))
    assert notification
    assert notification.title == "Reading Acme's website failed"
    assert db.scalar(select(Company.website_read_at)) is None
    assert client.get("/api/companies/acme/logo").status_code == 404


def test_deleting_a_company_keeps_its_website_runs(db, client):
    client.post("/api/companies", json={"name": "Acme", "website": "https://acme.test"})
    client.post("/api/companies/acme/read-website")
    client.delete("/api/companies/acme")
    run = db.scalar(select(Run))
    assert run
    db.refresh(run)
    assert run.company_id is None
