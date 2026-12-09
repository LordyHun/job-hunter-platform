import pytest

from app.sources import Posting
from app.sources.remote import countries, left_out, open_to, places

HOME = ["Portugal"]


def posting(
    location: str = "", title: str = "Python Engineer", description: str = "", remote=False
) -> Posting:
    return Posting(
        source="Feed",
        company="Acme",
        title=title,
        url="https://acme.test/jobs/1",
        location=location,
        description=description,
        remote=remote,
    )


def test_a_boards_work_mode_outranks_its_text():
    hybrid = posting("EU", description="Work remote two days a week.")
    hybrid.work_mode = "hybrid"
    assert left_out(hybrid, HOME) == "not remote"
    hybrid.work_mode = "onsite"
    assert left_out(hybrid, HOME) == "not remote"
    remote = posting("Lisbon")  # nothing in its text says remote
    assert left_out(remote, HOME) == "not remote"
    remote.work_mode = "remote"
    assert left_out(remote, HOME) is None


def test_roles_from_sites_with_only_remote_roles_count_as_remote():
    assert left_out(posting("Europe"), HOME) == "not remote"
    assert left_out(posting("Europe", remote=True), HOME) is None
    assert left_out(posting("USA", remote=True), HOME) == "remote only from elsewhere"


@pytest.mark.parametrize(
    ("location", "title", "description"),
    [
        ("Remote", "Python Engineer", ""),
        ("Lisbon; Remote", "Python Engineer", ""),
        ("Remote (EU)", "Python Engineer", ""),
        ("Remote (E.U. or UK)", "Python Engineer", ""),
        ("Europe Only", "Python Engineer", "Fully remote."),
        ("Remote, Worldwide", "Python Engineer", ""),
        ("Anywhere in the World", "Python Engineer", ""),
        ("Europe, LATAM, APAC, the U.S., Canada", "Remote Python Engineer", ""),
        ("REMOTE (Americas or Europe)", "Python Engineer", ""),
        ("Remote - EMEA", "Python Engineer", ""),
        ("Remote (US or CET ± 2 hours)", "Python Engineer", ""),
        ("Remote (Portugal)", "Python Engineer", ""),
        ("REMOTE or ONSITE (Berlin)", "Python Engineer", ""),
        # Not sure, so the AI decides.
        ("Berlin", "Python Engineer", "Remote-first: work from where you like."),
        ("Remote", "Python Engineer", "Help us build tools for US customers."),
        ("Remote", "Join us as Python Engineer", ""),
    ],
)
def test_keeps_roles_that_may_be_open(location, title, description):
    assert left_out(posting(location, title, description), HOME) is None


@pytest.mark.parametrize(
    ("location", "title", "description", "reason"),
    [
        ("Berlin", "Python Engineer", "Join our team in the office.", "not remote"),
        ("San Francisco, CA | ONSITE", "Python Engineer", "Remote work is possible.", "not remote"),
        ("Lisbon (Hybrid)", "Python Engineer", "Some remote days.", "not remote"),
        ("Hybrid", "Python Engineer", "Remote within Portugal, two days a month", "not remote"),
        ("USA Only", "Remote Python Engineer", "", "remote only from elsewhere"),
        ("REMOTE (US only)", "Python Engineer", "", "remote only from elsewhere"),
        ("Remote (U.S.)", "Python Engineer", "", "remote only from elsewhere"),
        ("Remote - US/Canada", "Python Engineer", "", "remote only from elsewhere"),
        ("REMOTE (US or India)", "Python Engineer", "", "remote only from elsewhere"),
        ("Remote", "Python Engineer (Brazil)", "", "remote only from elsewhere"),
        ("Germany; Remote", "Python Engineer", "Live in Germany.", "remote only from elsewhere"),
        ("Remote (UK)", "Python Engineer", "Our London office", "remote only from elsewhere"),
    ],
)
def test_leaves_out_roles_that_are_clearly_not_open(location, title, description, reason):
    assert left_out(posting(location, title, description), HOME) == reason


@pytest.mark.parametrize(
    ("location", "description"),
    [
        ("US Only", "A global leader, used worldwide."),
        ("LATAM", "We serve clients globally, anytime, anywhere."),
        ("Poland", "Work from anywhere in Poland."),
        ("USA", "If you are located in the European Economic Area, see our privacy notice."),
        ("UK, USA", "Experience with the EU AI Act."),
        ("United States", "We also hire anywhere in Europe."),  # rare, and left out too
    ],
)
def test_places_in_a_description_dont_keep_a_role(location, description):
    # The places a description names are mostly about something else.
    role = posting(location, description=description, remote=True)
    assert left_out(role, HOME) == "remote only from elsewhere"


def test_names_and_areas():
    assert places("Northern Ireland, New Zealand or the USA") == {
        "United Kingdom",
        "New Zealand",
        "United States",
    }
    assert places("Remote (Asia Pacific)") == {"Asia-Pacific"}
    in_text = places("Join us. US-based, then EMEA and apac")
    assert in_text == {"United States", "EMEA", "Asia-Pacific"}
    assert places("Remote (Global), or anywhere") == {"worldwide"}
    assert open_to(["Portugal"]) == {"worldwide", "Portugal", "EU", "EEA", "Europe", "EMEA"}
    assert open_to(["Canada"]) == {"worldwide", "Canada", "North America", "Americas"}


def test_reads_a_list_of_countries():
    assert countries(" portugal, UK,, Portugal ") == ["Portugal", "United Kingdom"]
    assert countries("") == []
    with pytest.raises(ValueError, match="Unknown countries: EU, Atlantis"):
        countries("Spain, EU, Atlantis")
