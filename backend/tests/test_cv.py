"""The detailed profile, its use in scout prompts, and CVs tailored to jobs. All made up."""

import copy
import io
import json
import zipfile
from datetime import UTC, datetime

import pytest
from cv_generator.profiles import assemble_profile_markdown
from sqlalchemy import select

from app import cv_profile, cv_render, tailoring
from app.cv_profile import Profile, ProfileProblem
from app.jobs import new_job
from app.models import Job, Notification, Run, TailoredCv
from app.scout import worker
from app.scout.prompt_builder import _share_out, build_prompt
from app.scout.runners import Answer
from app.scout.schedule import TAILOR, new_run
from app.sources import Posting, posting_check

# Contact details that must never reach an AI.
CONTACT = {
    "name": "Robin Sample",
    "address": {"city": "Springfield", "country": "Freedonia"},
    "phone": "+00 555 0199",
    "email": "robin@sample.test",
    "links": [{"label": "Site", "url": "https://robin.sample.test"}],
}
MAIN = {
    "candidate": {
        **CONTACT,
        "headline": "Senior Backend Engineer",
        "headline_variants": {"data": "Data Platform Engineer"},
        "summary": "Builds Python services.",
        "skills": [{"area": "Backend", "items": ["Python", "PostgreSQL", "Node.js"]}],
        "highlights": [
            {"id": "uptime", "subtitle": "Reliability", "text": "Kept a payments API at 99.99%."}
        ],
        "education": {
            "degrees": [{"degree": "BSc Physics", "institution": "Acme University"}],
            "certifications": [],
            "languages": [{"language": "English", "proficiency": "fluent"}],
        },
    }
}
JOBS = {
    "acme-rockets": {
        "position": "Staff Engineer",
        "company": "Acme Rockets",
        "duration": {"start": "Mar 2022", "end": "Present"},
        "location": "Remote",
        "technologies": ["Python", "Kafka"],
        "highlights": [{"id": "launch", "subtitle": "Launch", "text": "Shipped telemetry."}],
        "bullet_points": [
            {"id": "streams", "text": "Built event streams.", "tags": ["data"]},
            {"id": "mentor", "text": "Mentored four engineers.", "tags": ["people"]},
        ],
    },
    "globex": {
        "position": "Engineer",
        "company": "Globex",
        "duration": {"start": "Jan 2015", "end": "Feb 2022"},
        "location": "Berlin",
        "technologies": ["Django"],
        "highlights": [],
        "bullet_points": [{"id": "billing", "text": "Rewrote billing.", "tags": []}],
    },
    "initech": {
        "position": "Intern",
        "company": "Initech",
        "duration": {"start": "Jun 2014", "end": "Dec 2014"},
        "location": "Austin",
        "technologies": [],
        "highlights": [],
        "bullet_points": [{"id": "reports", "text": "Wrote TPS reports.", "tags": []}],
    },
}
ROLE = {
    "role": "Backend Engineer",
    "variant": "general",
    "main": "../main.json",
    "jobs_directory": "../jobs",
    "stylesheet": "../../cv_generator/styles/portfolio-green.css",
    "pages": [
        {"number": 1, "highlights": [{"source": "candidate", "id": "uptime"}]},
        {
            "number": 2,
            "section_title": "Experience",
            "jobs": [{"id": "acme-rockets", "bullet_points": ["streams"]}],
        },
        {
            "number": 3,
            "section_title": "Earlier Experience",
            "jobs": [{"id": "globex", "bullet_points": ["billing"]}],
            "education_sections": ["degrees"],
        },
    ],
}


def cv_files(top: str = "") -> dict[str, bytes]:
    files = {"main.json": MAIN, "roles/general.json": ROLE}
    files |= {f"jobs/{slug}.json": job for slug, job in JOBS.items()}
    return {top + name: json.dumps(data).encode() for name, data in files.items()}


def zipped(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


@pytest.fixture
def profile(db, user) -> Profile:
    imported = cv_profile.from_files(cv_files()).profile
    imported.hidden = {"initech"}
    cv_profile.save(db, user, imported)
    return cv_profile.load(db, user)


def test_import_splits_contact_details_and_sorts_jobs():
    imported = cv_profile.from_files(cv_files("cv_source/"))
    profile = imported.profile

    assert profile.contact == CONTACT
    assert not set(CONTACT) & set(profile.candidate)
    assert list(profile.jobs) == ["acme-rockets", "globex", "initech"]
    assert profile.roles["general"]["pages"] == ROLE["pages"]
    assert "main" not in profile.roles["general"]
    assert profile.styles == {"general": "portfolio-green"}
    assert imported.notes == []


def test_import_refuses_what_cv_gen_would_refuse():
    files = cv_files()
    files["jobs/globex.json"] = b"{not json"
    with pytest.raises(ProfileProblem, match=r"jobs/globex\.json isn't valid JSON"):
        cv_profile.from_files(files)

    role = json.loads(cv_files()["roles/general.json"])
    role["pages"][1]["jobs"][0]["bullet_points"] = ["nothing"]
    with pytest.raises(
        ProfileProblem, match=r"Unknown bullet point ID 'nothing'.*template 'general'"
    ):
        cv_profile.from_files(cv_files() | {"roles/general.json": json.dumps(role).encode()})

    with pytest.raises(ProfileProblem, match=r"No main\.json"):
        cv_profile.from_files({"jobs/globex.json": b"{}"})


def test_zip_round_trip_and_paths_outside_the_folder_are_ignored(db, user, profile):
    exported = cv_profile.to_zip(profile)
    again = cv_profile.from_zip(exported).profile
    assert again.contact == profile.contact
    assert again.candidate == profile.candidate
    assert again.jobs == profile.jobs
    assert again.roles == profile.roles

    sneaky = cv_files() | {"../evil.json": b"{}", "jobs/../../x.json": b"{}"}
    assert set(cv_profile.from_zip(zipped(sneaky)).profile.jobs) == set(JOBS)


def test_templates_cannot_use_hidden_jobs_or_deleted_items(db, user, profile):
    profile.hidden.add("globex")
    with pytest.raises(ProfileProblem, match=r"Unknown job ID 'globex'.*template 'general'"):
        cv_profile.save(db, user, profile)
    db.rollback()

    profile = cv_profile.load(db, user)
    profile.jobs["acme-rockets"]["bullet_points"].pop(0)  # "streams", which the template uses
    with pytest.raises(ProfileProblem, match="Unknown bullet point ID 'streams'"):
        cv_profile.save(db, user, profile)


def test_digest_has_experience_but_no_contact_details_or_hidden_jobs(profile):
    digest = cv_profile.digest(profile)

    assert "Staff Engineer at Acme Rockets, Remote, Mar 2022 to Present" in digest
    assert "Built event streams." in digest
    assert "Backend: Python, PostgreSQL, Node.js" in digest
    assert "Initech" not in digest
    assert "Data Platform Engineer" not in digest  # variants are for CVs, not the scout
    for value in ("Robin", "Sample", "555", "robin@", "Springfield", "robin.sample.test"):
        assert value not in digest


def test_scout_prompt_carries_the_digest_without_contact_details(db, user, schedule, profile):
    user.preferences = "Contracts from the EU only."
    run = new_run(schedule, "manual")
    run.started_at = datetime.now(UTC)
    db.add(run)
    db.commit()

    text = build_prompt(db, run).text

    assert "# About the candidate\n\nContracts from the EU only.\n" in text
    assert "## Experience and skills" in text
    assert "Built event streams." in text
    for value in ("Robin", "555", "robin@", "Springfield", "robin.sample.test"):
        assert value not in text


def test_postings_naming_your_skills_go_first_within_each_source(profile):
    def posting(number: int, text: str) -> Posting:
        return Posting(
            source="Feed", company=f"Acme {number}", title="Engineer", url="u", description=text
        )

    feed = [posting(1, "Ruby on Rails"), posting(2, "Python and PostgreSQL"), posting(3, "Node.js")]
    terms = cv_profile.skill_terms(profile)

    assert [p.company for p in _share_out(feed, terms)] == ["Acme 2", "Acme 3", "Acme 1"]
    assert [p.company for p in _share_out(feed)] == ["Acme 1", "Acme 2", "Acme 3"]
    # Whole words only: "Pythonic" and "postgresql-like" don't name the skills.
    assert "python" in terms
    assert "kafka" in terms


# --- Profile pages -----------------------------------------------------------------------------


def test_profile_api_imports_edits_and_exports(client, db, user):
    assert client.get("/api/profile/cv").json()["exists"] is False

    dry = client.post("/api/profile/cv/import?dry_run=true", content=zipped(cv_files()))
    assert dry.json() == {"saved": False, "jobs": 3, "templates": ["general"], "notes": []}
    assert client.get("/api/profile/cv").json()["exists"] is False
    assert client.post("/api/profile/cv/import", content=zipped(cv_files())).json()["saved"]

    profile = client.get("/api/profile/cv").json()
    assert profile["contact"] == CONTACT
    assert [j["slug"] for j in profile["jobs"]] == ["acme-rockets", "globex", "initech"]

    bad = client.put("/api/profile/cv/candidate", json={"candidate": {"headline": "Only this"}})
    assert bad.status_code == 422
    assert "'summary' in the profile" in bad.json()["detail"]

    used = client.delete("/api/profile/cv/jobs/globex")
    assert used.status_code == 422
    assert "template 'general'" in used.json()["detail"]
    assert client.delete("/api/profile/cv/jobs/initech").status_code == 200

    job = JOBS["globex"] | {"position": "Senior Engineer"}
    saved = client.put("/api/profile/cv/jobs/globex", json={"slug": "globex", "content": job})
    assert saved.json()["jobs"][1]["content"]["position"] == "Senior Engineer"

    with zipfile.ZipFile(io.BytesIO(client.get("/api/profile/cv/export").content)) as archive:
        assert sorted(archive.namelist()) == [
            "cv_source/jobs/acme-rockets.json",
            "cv_source/jobs/globex.json",
            "cv_source/main.json",
            "cv_source/roles/general.json",
        ]

    pdf = client.get("/api/profile/cv/templates/general/pdf")
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF")


def test_profile_api_is_per_user(client, db, user):
    from tests.conftest import log_in, make_user

    client.post("/api/profile/cv/import", content=zipped(cv_files()))
    make_user(db, "kim")
    assert log_in("kim").get("/api/profile/cv").json()["exists"] is False


# --- Tailoring ---------------------------------------------------------------------------------


def choice(**changes) -> dict:
    return {
        "reasons": "Streams and uptime match.",
        "gaps": "Go",
        "variant": "data",
        "pages": [
            {
                "number": 1,
                "highlights": [
                    {"job_id": "acme-rockets", "id": "launch"},
                    {"job_id": None, "id": "uptime"},
                    {"job_id": None, "id": "made-up"},
                ],
                "jobs": [],
            },
            {
                "number": 2,
                "highlights": [],
                "jobs": [
                    {
                        "id": "acme-rockets",
                        "bullet_points": ["mentor", "streams", "invented"],
                        "highlight_bullet_positions": [{"id": "launch", "position": 1}],
                    },
                    {
                        "id": "initech",
                        "bullet_points": ["reports"],
                        "highlight_bullet_positions": [],
                    },
                ],
            },
            {
                "number": 3,
                "highlights": [],
                "jobs": [{"id": "globex", "bullet_points": [], "highlight_bullet_positions": []}],
            },
        ],
    } | changes


def test_choice_keeps_only_items_that_exist_and_may_be_used(profile):
    selection, warnings = tailoring.clean_choice(
        tailoring.Choice.model_validate(choice()), profile, "general"
    )

    assert selection["variant"] == "data"
    one, two, three = selection["pages"]
    assert one["highlights"] == [
        {"source": "job", "job_id": "acme-rockets", "id": "launch"},
        {"source": "candidate", "id": "uptime"},
    ]
    # The launch highlight is on page 1 too. Its position stays, and cv-gen leaves it out there.
    assert two == {
        "number": 2,
        "section_title": "Experience",
        "jobs": [
            {
                "id": "acme-rockets",
                "bullet_points": ["mentor", "streams"],
                "highlight_bullet_positions": {"launch": 1},
            }
        ],
    }
    assert three["section_title"] == "Earlier Experience"
    assert three["education_sections"] == ["degrees"]
    assert warnings == [
        "Left out unknown highlight None/made-up",
        "Left out unknown bullet points of 'acme-rockets'",
        "Left out unknown or hidden job 'initech'",
    ]

    _, warnings = tailoring.clean_choice(
        tailoring.Choice.model_validate(choice(variant="poetry")), profile, "general"
    )
    assert "Unknown wording variant 'poetry': used the template's" in warnings


def test_highlights_among_bullet_points_keep_their_places_when_page_one_shows_one(profile):
    acme = copy.deepcopy(profile.jobs["acme-rockets"])
    acme["highlights"].append({"id": "pager", "subtitle": "On call", "text": "Halved pages."})
    profile.jobs["acme-rockets"] = acme
    picked = choice()
    picked["pages"][1]["jobs"][0] = {
        "id": "acme-rockets",
        "bullet_points": ["streams"],
        "highlight_bullet_positions": [
            {"id": "launch", "position": 1},
            {"id": "pager", "position": 2},
        ],
    }

    selection, _ = tailoring.clean_choice(
        tailoring.Choice.model_validate(picked), profile, "general"
    )
    markdown = assemble_profile_markdown(cv_profile.resolve(profile, selection, False))

    # Page 1 shows launch, so it is left out of the bullet points, and pager, placed after it,
    # still comes before the bullet point.
    acme_lines = {"- Halved pages.", "- Built event streams.", "- Shipped telemetry."}
    bullets = [line for line in markdown.splitlines() if line in acme_lines]
    assert bullets == ["- Halved pages.", "- Built event streams."]


def test_tailoring_prompt_lists_items_but_no_contact_details(profile):
    text = tailoring.build_prompt(profile, "Remote only", "general", "We want <b>Kafka</b>")

    assert '"id": "streams"' in text
    assert "Data Platform Engineer" in text
    assert "Remote only" in text
    assert "\\u003cb>Kafka" in text  # the posting can't close its section
    assert "Wrote TPS reports." not in text  # hidden job
    for value in ("Robin", "555", "robin@", "Springfield", "robin.sample.test"):
        assert value not in text


SUMMARY = {"title": "Earlier Experience", "text": "Ten years of Python at Globex and others."}


def test_cvs_are_compact_whenever_the_profile_has_a_summary(profile, monkeypatch):
    from cv_generator import cli

    real = cli.render_role_pdf
    used: list[bool] = []

    def spy(role, stylesheet, compact=False):
        used.append(compact)
        return real(role, stylesheet, compact=compact)

    monkeypatch.setattr(cli, "render_role_pdf", spy)
    template = profile.roles["general"]

    pdf, warnings = cv_render.render_pdf(profile, template, None)
    assert pdf.startswith(b"%PDF")
    assert warnings[0] == cv_render.NOT_COMPACT

    profile.candidate["compact_earlier_experience"] = SUMMARY
    _, warnings = cv_render.render_pdf(profile, template, "portfolio-green")
    assert cv_render.NOT_COMPACT not in warnings

    no_earlier = {**template, "pages": template["pages"][:2]}
    _, warnings = cv_render.render_pdf(profile, no_earlier, None)
    assert warnings[0] == cv_render.NOT_COMPACT
    assert used == [False, True, False]


def test_compact_cvs_keep_the_templates_earlier_experience(profile):
    profile.candidate["compact_earlier_experience"] = SUMMARY
    picks = choice()
    # The AI is told to leave it empty. Whatever it sends there is ignored.
    picks["pages"][2]["jobs"] = [
        {"id": "initech", "bullet_points": ["reports"], "highlight_bullet_positions": []}
    ]

    selection, warnings = tailoring.clean_choice(
        tailoring.Choice.model_validate(picks), profile, "general"
    )

    assert selection["pages"][2] == ROLE["pages"][2]
    assert warnings == [
        "Left out unknown highlight None/made-up",
        "Left out unknown bullet points of 'acme-rockets'",
        "Left out unknown or hidden job 'initech'",  # from page 2
    ]
    text = tailoring.build_prompt(profile, "", "general", "We want Kafka")
    assert tailoring.COMPACT_NOTE.strip() in text
    del profile.candidate["compact_earlier_experience"]
    text = tailoring.build_prompt(profile, "", "general", "We want Kafka")
    assert tailoring.COMPACT_NOTE.strip() not in text


@pytest.fixture
def job(db, user) -> Job:
    job = new_job(user.id, "Acme Rockets", "Platform Engineer", "https://acme.test/jobs/1")
    job.details = {}
    job.source = "Added by you"
    db.add(job)
    db.commit()
    return job


def test_tailor_cv_from_button_to_pdf(client, db, user, profile, job, monkeypatch):
    calls = []

    def fake_ai(prompt, model, schema, web):
        calls.append((prompt, web, schema))
        return Answer(json.dumps(choice()))

    monkeypatch.setitem(tailoring.RUNNERS, "codex", fake_ai)
    monkeypatch.setattr(worker, "plan_usage", lambda provider: None)
    no_page = client.post(
        f"/api/jobs/{job.id}/cvs", json={"template": "general", "provider": "codex"}
    )
    assert no_page.status_code == 201

    def unreadable(url):
        raise posting_check.UnsafeUrl(url)

    monkeypatch.setattr(tailoring, "fetch_public_page", unreadable)
    failed = db.get_one(Run, no_page.json()["run_id"])
    worker.execute(db, failed)
    assert failed.status == "failed"
    assert "Paste it instead" in (failed.error or "")

    pasted = "Platform Engineer at Acme Rockets. " * 10
    created = client.post(
        f"/api/jobs/{job.id}/cvs",
        json={"template": "general", "provider": "codex", "posting_text": pasted},
    ).json()
    assert created["status"] == "queued"
    worker.execute(db, db.get_one(Run, created["run_id"]))

    cv = client.get(f"/api/jobs/{job.id}/cvs/{created['id']}").json()
    assert cv["status"] == "succeeded"
    assert cv["selection"]["variant"] == "data"
    assert cv["ai_note"].startswith("Streams and uptime match.")
    prompt, web, schema = calls[-1]
    assert web is False
    assert schema == tailoring.SCHEMA
    assert pasted.strip() in prompt
    assert db.scalar(select(Notification.title).where(Notification.kind == "cv_picked")) == (
        "CV picked for Acme Rockets: Platform Engineer"
    )

    # You can change the picks before making the PDF, and they are checked.
    selection = cv["selection"]
    selection["pages"][1]["jobs"][0]["bullet_points"] = ["streams"]
    changed = client.put(
        f"/api/jobs/{job.id}/cvs/{cv['id']}",
        json={"selection": selection, "style": "portfolio"},
    )
    assert changed.status_code == 200
    selection["pages"][1]["jobs"][0]["bullet_points"] = ["made-up"]
    refused = client.put(
        f"/api/jobs/{job.id}/cvs/{cv['id']}",
        json={"selection": selection, "style": None},
    )
    assert refused.status_code == 422

    assert client.get(f"/api/jobs/{job.id}/cvs/{cv['id']}/pdf").status_code == 404
    made = client.post(f"/api/jobs/{job.id}/cvs/{cv['id']}/pdf").json()
    assert made["pdf_made_at"]
    pdf = client.get(f"/api/jobs/{job.id}/cvs/{cv['id']}/pdf")
    assert pdf.content.startswith(b"%PDF")
    assert "cv-acme-rockets-platform-engineer.pdf" in pdf.headers["content-disposition"]
    client.post(f"/api/jobs/{job.id}/cvs/{cv['id']}/pdf")
    events = [e["type"] for e in client.get(f"/api/jobs/{job.id}").json()["events"]]
    assert events.count("cv_made") == 1
    assert client.get(f"/api/jobs/{job.id}").json()["application_status"] == "new"


def test_tailoring_uses_the_saved_posting_and_fails_clearly(db, user, profile, job, monkeypatch):
    monkeypatch.setattr(worker, "plan_usage", lambda provider: None)
    not_json = Answer("not json")
    monkeypatch.setitem(tailoring.RUNNERS, "claude", lambda prompt, model, schema, web: not_json)
    job.posting_text = "We need a Python engineer who knows Kafka. " * 10
    run = Run(user_id=user.id, provider="claude", trigger=TAILOR)
    db.add(run)
    db.flush()
    db.add(
        TailoredCv(user_id=user.id, job_id=job.id, run_id=run.id, template="general", warnings=[])
    )
    db.commit()

    worker.execute(db, run)

    assert run.status == "failed"
    assert "wasn't a valid choice" in (run.error or "")
    assert "Python engineer who knows Kafka" in (run.prompt_text or "")
    titles = db.scalars(select(Notification.title)).all()
    assert titles == ["Picking a CV failed for Acme Rockets: Platform Engineer"]


def test_cvs_belong_to_their_user(client, db, user, profile, job):
    from tests.conftest import log_in, make_user

    created = client.post(
        f"/api/jobs/{job.id}/cvs",
        json={"template": "general", "provider": "codex", "posting_text": "x" * 300},
    ).json()
    make_user(db, "kim")
    other = log_in("kim")
    assert other.get(f"/api/jobs/{job.id}/cvs/{created['id']}").status_code == 404
    assert other.post(f"/api/jobs/{job.id}/cvs/{created['id']}/pdf").status_code == 404
