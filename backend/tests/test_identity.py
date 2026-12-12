import re

import pytest

from app.identity import _without_notes, company_key, title_key
from app.time_limits import time_limit


def test_company_names_written_differently_match():
    assert company_key("Acme (Rockets)") == company_key("ACME Ltd.") == company_key("acme")
    assert company_key("Café Ünal") == company_key("cafe unal")
    assert company_key("Acme") != company_key("Acme Labs")


@pytest.mark.parametrize(
    "name",
    [
        "Acme (Rockets) Ltd",
        "Acme(Rockets)Corp",
        "Acme ((Rockets) Ltd",
        "Acme (Rockets (UK)) Ltd",
        "Acme (Rockets",
        "Acme ) (Rockets) (UK",
        "(Acme) (Rockets)",
        "Acme (Rockets\nUK) Ltd",
        "Acme (a)\n(b) (c",
        "((((",
        "",
    ],
)
def test_notes_in_brackets_go_as_they_always_have(name):
    # Saved company keys were made with this pattern, so they must still match.
    assert _without_notes(name) == re.sub(r"\(.*?\)", " ", name)


def test_a_long_run_of_brackets_is_quick():
    with time_limit(2, TimeoutError("company_key took too long")):
        assert company_key("(" * 200_000 + "Acme") == "acme"


def test_titles_ignore_punctuation_only():
    assert title_key("Senior Engineer — Platform") == title_key("Senior Engineer - Platform")
    assert title_key("C++ Engineer") != title_key("C Engineer")
