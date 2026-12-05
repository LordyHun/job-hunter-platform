from app.identity import company_key, title_key


def test_company_names_written_differently_match():
    assert company_key("Acme (Rockets)") == company_key("ACME Ltd.") == company_key("acme")
    assert company_key("Café Ünal") == company_key("cafe unal")
    assert company_key("Acme") != company_key("Acme Labs")


def test_titles_ignore_punctuation_only():
    assert title_key("Senior Engineer — Platform") == title_key("Senior Engineer - Platform")
    assert title_key("C++ Engineer") != title_key("C Engineer")
