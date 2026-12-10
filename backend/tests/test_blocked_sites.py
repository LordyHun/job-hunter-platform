import json
import subprocess

import httpx
import pytest

from app.jobs import new_job
from app.models import Run
from app.scout import worker
from app.scout.runners import Answer, claude
from app.scout.schedule import POSTING_CHECK, new_run
from app.sources import posting_check
from app.sources.blocked_sites import is_blocked

LINKEDIN = "https://www.linkedin.com/jobs/view/12345"
LEVELS = "https://levels.fyi/jobs?jobId=12345"


@pytest.mark.parametrize(
    "url",
    [
        LINKEDIN,
        LEVELS,
        "http://gr.LinkedIn.com./jobs",
        "https://lnkd.in/abc",
        "https://www.levels.fyi",
    ],
)
def test_blocked_links(url):
    assert is_blocked(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://acme.test/jobs/1?source=linkedin.com",
        "https://notlinkedin.com/jobs",
        "https://linkedin.com.acme.test/jobs",
        "not a link",
        "http://[",
        None,
    ],
)
def test_other_links(url):
    assert not is_blocked(url)


@pytest.mark.parametrize("target", [LINKEDIN, LEVELS])
def test_redirects_to_blocked_sites_are_not_followed(monkeypatch, target):
    asked = []

    def answer(request):
        asked.append(request.url.host)
        return httpx.Response(302, headers={"location": target})

    client = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(answer), **kw)
    )
    monkeypatch.setattr(posting_check, "_require_public", lambda url: None)
    assert posting_check.check_page("https://acme.test/jobs/1") == "unclear"
    assert posting_check.check_page(target) == "unclear"
    assert asked == ["acme.test"]


def test_posting_checks_never_open_blocked_links(db, user, monkeypatch):
    def check(url, boards):
        assert not is_blocked(url), "a blocked link was opened"
        return "open"

    monkeypatch.setattr(posting_check, "check_posting", check)
    jobs = [
        new_job(user.id, "Acme", title, url, source="test", details={})
        for title, url in [("Baker", LINKEDIN), ("Cook", LEVELS), ("Chef", "https://acme.test/1")]
    ]
    db.add_all(jobs)
    run = Run(user_id=user.id, provider=POSTING_CHECK, trigger="manual")
    db.add(run)
    worker.execute(db, run)
    assert run.summary == "Not checked: 2. Still open: 1."
    assert [job.last_checked_at is None for job in jobs] == [True, True, False]


def test_the_ai_is_not_asked_to_open_blocked_links(db, user, schedule, monkeypatch):
    monkeypatch.setattr(posting_check, "check_posting", lambda url, boards: "unclear")
    db.add(new_job(user.id, "Acme", "Baker", LINKEDIN, source="test", details={}))
    db.add(new_job(user.id, "Acme", "Chef", "https://acme.test/1", source="test", details={}))
    answer = json.dumps({"summary": "Done", "jobs": [], "rechecks": []})
    monkeypatch.setitem(worker.RUNNERS, "claude", lambda prompt, model: Answer(answer))
    run = new_run(schedule, "manual")
    db.add(run)
    db.commit()
    worker.execute(db, run)
    assert run.prompt_text
    assert "Never open pages on linkedin.com, lnkd.in or levels.fyi" in run.prompt_text
    assert "https://acme.test/1" in run.prompt_text
    assert LINKEDIN not in run.prompt_text


def test_claude_is_denied_fetching_blocked_sites(monkeypatch):
    used = []

    def run_tool(args, *_):
        used.extend(args)
        answer = json.dumps({"type": "result", "structured_output": {}})
        return subprocess.CompletedProcess(args, 0, stdout=answer, stderr="")

    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "test-token")
    monkeypatch.setattr(claude, "run_tool", run_tool)
    with pytest.raises(claude.RunnerError):  # the empty answer; only the arguments matter here
        claude.run("prompt", None)
    denied = used[used.index("--disallowedTools") + 1].split(",")
    for domain in ("linkedin.com", "lnkd.in", "levels.fyi"):
        assert f"WebFetch(domain:{domain})" in denied
        assert f"WebFetch(domain:*.{domain})" in denied
