from app.api import jobs
from tests.conftest import log_in, make_user
from tests.test_scout import add_just_before


def test_login_is_required(db, user):
    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app, base_url="https://testserver")
    assert client.get("/api/jobs").status_code == 401
    wrong = {"username": "sam", "password": "wrong"}
    assert client.post("/api/login", json=wrong).status_code == 401


def test_status_change_adds_one_event(client):
    job = client.post("/api/jobs", json={"company": "Acme", "title": "Engineer"}).json()
    assert (
        client.post("/api/jobs", json={"company": "Acme", "title": "Engineer"}).status_code == 409
    )
    event = {"type": "applied", "occurred_at": "2026-05-01T09:00:00+03:00", "note": "Via email"}
    job = client.post(f"/api/jobs/{job['id']}/events", json=event).json()
    assert job["application_status"] == "applied"
    assert [e["type"] for e in job["events"]] == ["applied", "found"]  # backdated
    job = client.delete(f"/api/jobs/{job['id']}/events/{job['events'][0]['id']}").json()
    assert job["application_status"] == "new"


def test_adding_a_job_that_was_just_saved_says_it_is_tracked(client, monkeypatch):
    add_just_before(monkeypatch, jobs, "Engineer")
    response = client.post("/api/jobs", json={"company": "Acme GmbH", "title": "Engineer"})
    assert response.status_code == 409
    assert response.json() == {"detail": "Already tracked as Acme GmbH: Engineer"}
    assert len(client.get("/api/jobs").json()) == 1


def test_you_can_mark_a_posting_removed_and_open(client):
    job = client.post("/api/jobs", json={"company": "Acme", "title": "Engineer"}).json()
    body = {"status": "removed", "note": "The company has shut down"}
    job = client.put(f"/api/jobs/{job['id']}/posting", json=body).json()
    assert (job["posting_status"], job["removed_by_user"]) == ("removed", True)
    removed = job["events"][-1]
    assert (removed["type"], removed["note"]) == ("posting_removed", "The company has shut down")
    path = f"/api/jobs/{job['id']}/events/{removed['id']}"
    assert client.delete(path).status_code == 409  # undone with the button instead
    job = client.put(f"/api/jobs/{job['id']}/posting", json={"status": "open"}).json()
    assert (job["posting_status"], job["removed_by_user"]) == ("open", False)


def test_other_users_see_nothing(db, client, schedule):
    job = client.post("/api/jobs", json={"company": "Acme", "title": "Engineer"}).json()
    make_user(db, "alex")
    other = log_in("alex")
    assert other.get("/api/jobs").json() == []
    assert other.get("/api/schedules").json() == []
    assert other.get(f"/api/jobs/{job['id']}").status_code == 404
    assert other.post(f"/api/schedules/{schedule.id}/run").status_code == 404
    stolen = {"prompt_id": schedule.prompt_id, "provider": "claude", "cron": "0 8 * * *"}
    assert other.post("/api/schedules", json=stolen).status_code == 404
    assert other.post("/api/runs", json=stolen).status_code == 404


def test_run_now_queues_once(client, schedule):
    assert client.post(f"/api/schedules/{schedule.id}/run").status_code == 201
    assert client.post(f"/api/schedules/{schedule.id}/run").status_code == 409


def test_prompt_runs_without_a_schedule(client, schedule):
    body = {"prompt_id": schedule.prompt_id, "provider": "codex"}
    run = client.post("/api/runs", json=body)
    assert run.status_code == 201
    assert (run.json()["schedule_id"], run.json()["status"]) == (None, "queued")
    assert client.post("/api/runs", json=body).status_code == 409


def test_posting_check_waits_for_other_runs(client):
    assert client.post("/api/posting-checks").status_code == 201
    assert client.post("/api/posting-checks").status_code == 409


def test_prompt_remote_from_takes_known_countries(client):
    body = {"name": "Scout", "body": "Python roles", "remote_from": "portugal, uk"}
    prompt = client.post("/api/prompts", json=body)
    assert prompt.json()["remote_from"] == "Portugal, United Kingdom"
    wrong = client.put(f"/api/prompts/{prompt.json()['id']}", json=body | {"remote_from": "Europe"})
    assert wrong.status_code == 422
    assert "Unknown countries: Europe" in wrong.json()["detail"][0]["msg"]


def test_schedule_checks_its_timing(client, schedule):
    body = {"prompt_id": schedule.prompt_id, "provider": "codex", "cron": "often"}
    assert client.post("/api/schedules", json=body).status_code == 422


def test_jobs_show_when_their_company_is_excluded(client):
    client.post("/api/jobs", json={"company": "Acme", "title": "Engineer"})
    assert [j["company_excluded"] for j in client.get("/api/jobs").json()] == [False]
    client.post("/api/companies", json={"name": "ACME Ltd", "excluded": True})
    assert [j["company_excluded"] for j in client.get("/api/jobs").json()] == [True]


def test_a_job_says_when_its_company_is_excluded(db, client):
    job = client.post("/api/jobs", json={"company": "Acme", "title": "Engineer"}).json()
    assert job["company_excluded"] is False
    make_user(db, "alex")
    log_in("alex").post("/api/companies", json={"name": "Acme", "excluded": True})
    assert client.get(f"/api/jobs/{job['id']}").json()["company_excluded"] is False
    # As the job page's Exclude company button sends it, with the job's company name.
    body = {"name": "Acme", "excluded": True, "excluded_reason": "Pays too little"}
    company = client.post("/api/companies", json=body).json()
    assert (company["name"], company["excluded_reason"]) == ("Acme", "Pays too little")
    assert client.get(f"/api/jobs/{job['id']}").json()["company_excluded"] is True
    notes = {"notes": "Not for me", "follow_up_on": None}
    assert client.patch(f"/api/jobs/{job['id']}", json=notes).json()["company_excluded"] is True


def test_excluding_a_watched_company_keeps_its_name_and_board(client):
    board = "https://jobs.ashbyhq.com/acme"
    client.post("/api/companies", json={"name": "Acme", "board_url": board})
    client.post("/api/companies", json={"name": "Acme Ltd", "excluded": True})
    [company] = client.get("/api/companies").json()
    assert (company["name"], company["excluded"], company["board_kind"]) == ("Acme", True, "ashby")


def test_a_job_says_which_board_its_posting_is_on_and_which_its_company_is_watched_on(db, client):
    url = "https://jobs.ashbyhq.com/acme/0b6a3a3e-1c1d-4f5e-9a8b-7c6d5e4f3a2b"
    job = client.post("/api/jobs", json={"company": "Acme", "title": "Engineer", "url": url}).json()
    board = "https://jobs.ashbyhq.com/acme"
    assert (job["posting_board"], job["company_board"]) == (board, None)
    make_user(db, "alex")
    log_in("alex").post("/api/companies", json={"name": "Acme", "board_url": board})
    assert client.get(f"/api/jobs/{job['id']}").json()["company_board"] is None
    # As the job page's Watch board button sends it, with the job's company name.
    company = client.post("/api/companies", json={"name": "Acme", "board_url": board}).json()
    assert (company["board_kind"], company["board_slug"]) == ("ashby", "acme")
    assert client.get(f"/api/jobs/{job['id']}").json()["company_board"] == board
    elsewhere = {"company": "ACME Ltd", "title": "Baker", "url": "https://acme.test/jobs/1"}
    job = client.post("/api/jobs", json=elsewhere).json()
    assert (job["posting_board"], job["company_board"]) == (None, board)


def test_an_embedded_posting_offers_its_board_once_it_is_found(db, client):
    from app.models import Job

    url = "https://acme.test/careers?gh_jid=4012345"
    job = client.post("/api/jobs", json={"company": "Acme", "title": "Engineer", "url": url}).json()
    assert job["posting_board"] is None
    saved = db.get(Job, job["id"])
    saved.board_url = "https://job-boards.eu.greenhouse.io/acme/jobs/4012345"
    db.commit()
    job = client.get(f"/api/jobs/{job['id']}").json()
    assert job["posting_board"] == "https://job-boards.greenhouse.io/acme"


def test_job_links_lose_tracking_and_must_have_a_usable_name(client):
    url = "https://acme.test/jobs/12345?utm_source=news&gclid=x1"
    job = client.post("/api/jobs", json={"company": "Acme", "title": "Engineer", "url": url})
    assert job.json()["url"] == "https://acme.test/jobs/12345"
    bad = {"company": "Acme", "title": "Baker", "url": "https://jobs..acme.test/1"}
    response = client.post("/api/jobs", json=bad)
    assert response.status_code == 422
    assert "isn't valid" in response.json()["detail"][0]["msg"]


def test_the_page_is_checked_for_a_new_version_on_every_visit(tmp_path):
    from fastapi.testclient import TestClient
    from starlette.applications import Starlette
    from starlette.routing import Mount

    from app.main import ReactApp

    (tmp_path / "index.html").write_text("<p>App</p>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "index-a1b2.js").write_text("")
    client = TestClient(Starlette(routes=[Mount("/", ReactApp(directory=tmp_path, html=True))]))
    for page in ("/", "/jobs/5"):
        response = client.get(page)
        assert (response.text, response.headers["cache-control"]) == ("<p>App</p>", "no-cache")
    assert "cache-control" not in client.get("/assets/index-a1b2.js").headers
