from openpyxl import Workbook
from sqlalchemy import select

from app.importer import MAPPED, import_prompt, import_tracker
from app.models import Company, Job, Prompt

LINK = "https://jobs.ashbyhq.com/{}/0a1b2c3d-1111-2222-3333-444455556666"
ROWS: list[dict[str, object]] = [
    {"Company": "Acme", "Title": "Engineer", "Original Application URL": LINK.format("acme")},
    {
        "Company": "Acme",
        "Title": "Engineer",
        "Original Application URL": LINK.format("acme"),
        "Application Status": "Rejected before interview",
        "Applied Date": 46143,  # 1 May 2026
        "Outcome": "Rejected — 2026-05-09",
        "Follow-up Date": "Rejected, no follow-up",
    },
    {"Company": "Bolt", "Title": "Lead", "Original Application URL": LINK.format("acme")},
    {"Company": "Bolt", "Title": "Lead"},
    {"Company": "Cost Co", "Title": "Dev", "User Notes": "Excluded. Do not reintroduce."},
    {"Original Application URL": LINK.format("orphan")},
]


def make_tracker(path):
    workbook = Workbook()
    profile = workbook.worksheets[0]
    profile.title = "Profile"
    profile.append(["Field", "Value"])
    profile.append(["Core strengths", "Python"])
    jobs = workbook.create_sheet("Jobs")
    header = [*sorted(MAPPED), "Application Priority"]
    jobs.append(header)
    for row in ROWS:
        jobs.append([row.get(column) for column in header])
    workbook.save(path)
    return path


def test_import_merges_duplicates_and_can_run_twice(db, user, tmp_path):
    tracker = make_tracker(tmp_path / "tracker.xlsx")
    for _ in range(2):
        list(import_tracker(db, user, tracker))
        jobs = {j.company: j for j in db.scalars(select(Job))}
        assert jobs.keys() == {"Acme", "Bolt", "Cost Co"}
        events = [(e.type, e.occurred_at.date().isoformat()) for e in jobs["Acme"].events]
        assert events == [
            ("found", "2026-05-01"),
            ("applied", "2026-05-01"),
            ("rejected", "2026-05-09"),
        ]
        assert jobs["Acme"].application_status == "rejected"
        assert jobs["Bolt"].url is None  # its rows disagree about the link
    companies = {c.name: c.excluded for c in db.scalars(select(Company))}
    assert companies == {"Acme": False, "Cost Co": True}
    assert user.preferences == "Core strengths: Python"


def test_prompt_import_drops_workbook_instructions(db, user, tmp_path):
    path = tmp_path / "prompt.md"
    path.write_text(
        "Update the workbook.\n\nROLE FILTERS:\n- Python\n\nTRACKER INTEGRITY:\n- Return the xlsx\n"
    )
    import_prompt(db, user, path, "python")
    assert db.scalar(select(Prompt)).body == "ROLE FILTERS:\n- Python"
