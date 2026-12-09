"""Decides, without AI, which postings can't be remote roles open to someone in given countries.

Only clear cases are left out: a posting that never says remote, or whose location or title names
only other places. Anything else goes to the AI, because leaving out a good role costs more than
letting a bad one through.
"""

import re
from collections.abc import Collection, Iterable

from app.sources import Posting

# Areas a posting can limit a role to, with the names postings use for them.
AREAS = {
    "EU": ("eu", "european union"),
    "EEA": ("eea", "european economic area"),
    # A posting asking for overlap with CET or EET hires in Europe.
    "Europe": ("europe", "european", "cet", "cest", "eet", "eest"),
    "EMEA": ("emea",),
    "Americas": ("americas",),
    "North America": ("north america",),
    "Latin America": ("latin america", "latam", "south america", "central america"),
    "Asia": ("asia",),
    "Asia-Pacific": ("apac", "asia pacific", "asia-pacific"),
    "Middle East": ("middle east", "mena"),
    "Africa": ("africa",),
    "Oceania": ("oceania",),
}
WORLDWIDE = ("anywhere", "global", "globally", "international", "world wide", "worldwide")

_EU = ("EU", "EEA", "Europe", "EMEA")
_EUROPE = ("Europe", "EMEA")
_LATIN = ("Latin America", "Americas")
_ASIA = ("Asia", "Asia-Pacific")
_MIDDLE_EAST = ("Middle East", "EMEA")
_AFRICA = ("Africa", "EMEA")
# Each country, with the areas it is in, then other names for it.
COUNTRIES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "Austria": (_EU, ("österreich",)),
    "Belgium": (_EU, ()),
    "Bulgaria": (_EU, ()),
    "Croatia": (_EU, ()),
    "Cyprus": (_EU, ()),
    "Czechia": (_EU, ("czech republic",)),
    "Denmark": (_EU, ()),
    "Estonia": (_EU, ()),
    "Finland": (_EU, ()),
    "France": (_EU, ()),
    "Germany": (_EU, ("deutschland",)),
    "Greece": (_EU, ("hellas",)),
    "Hungary": (_EU, ()),
    "Ireland": (_EU, ()),
    "Italy": (_EU, ()),
    "Latvia": (_EU, ()),
    "Lithuania": (_EU, ()),
    "Luxembourg": (_EU, ()),
    "Malta": (_EU, ()),
    "Netherlands": (_EU, ("holland",)),
    "Poland": (_EU, ()),
    "Portugal": (_EU, ()),
    "Romania": (_EU, ()),
    "Slovakia": (_EU, ()),
    "Slovenia": (_EU, ()),
    "Spain": (_EU, ()),
    "Sweden": (_EU, ()),
    "Iceland": (("EEA", *_EUROPE), ()),
    "Liechtenstein": (("EEA", *_EUROPE), ()),
    "Norway": (("EEA", *_EUROPE), ()),
    "Albania": (_EUROPE, ()),
    "Andorra": (_EUROPE, ()),
    "Armenia": (_EUROPE, ()),
    "Belarus": (_EUROPE, ()),
    "Bosnia and Herzegovina": (_EUROPE, ("bosnia",)),
    "Georgia": ((*_EUROPE, "Asia"), ()),
    "Kosovo": (_EUROPE, ()),
    "Moldova": (_EUROPE, ()),
    "Monaco": (_EUROPE, ()),
    "Montenegro": (_EUROPE, ()),
    "North Macedonia": (_EUROPE, ("macedonia",)),
    "Russia": ((*_EUROPE, "Asia"), ()),
    "San Marino": (_EUROPE, ()),
    "Serbia": (_EUROPE, ()),
    "Switzerland": (_EUROPE, ()),
    "Turkey": ((*_EUROPE, "Middle East"), ("türkiye", "turkiye")),
    "Ukraine": (_EUROPE, ()),
    "United Kingdom": (
        _EUROPE,
        ("UK", "great britain", "britain", "england", "scotland", "wales", "northern ireland"),
    ),
    "United States": (
        ("North America", "Americas"),
        ("US", "USA", "united states of america"),
    ),
    "Canada": (("North America", "Americas"), ()),
    "Mexico": (("North America", *_LATIN), ()),
    "Argentina": (_LATIN, ()),
    "Bolivia": (_LATIN, ()),
    "Brazil": (_LATIN, ("brasil",)),
    "Chile": (_LATIN, ()),
    "Colombia": (_LATIN, ()),
    "Costa Rica": (_LATIN, ()),
    "Dominican Republic": (_LATIN, ()),
    "Ecuador": (_LATIN, ()),
    "Guatemala": (_LATIN, ()),
    "Panama": (_LATIN, ()),
    "Paraguay": (_LATIN, ()),
    "Peru": (_LATIN, ()),
    "Uruguay": (_LATIN, ()),
    "Venezuela": (_LATIN, ()),
    "Bangladesh": (_ASIA, ()),
    "China": (_ASIA, ()),
    "Hong Kong": (_ASIA, ()),
    "India": (_ASIA, ()),
    "Indonesia": (_ASIA, ()),
    "Japan": (_ASIA, ()),
    "Malaysia": (_ASIA, ()),
    "Nepal": (_ASIA, ()),
    "Pakistan": (_ASIA, ()),
    "Philippines": (_ASIA, ()),
    "Singapore": (_ASIA, ()),
    "South Korea": (_ASIA, ("korea",)),
    "Sri Lanka": (_ASIA, ()),
    "Taiwan": (_ASIA, ()),
    "Thailand": (_ASIA, ()),
    "Vietnam": (_ASIA, ("viet nam",)),
    "Australia": (("Oceania", "Asia-Pacific"), ()),
    "New Zealand": (("Oceania", "Asia-Pacific"), ()),
    "Israel": (_MIDDLE_EAST, ()),
    "Jordan": (_MIDDLE_EAST, ()),
    "Lebanon": (_MIDDLE_EAST, ()),
    "Qatar": (_MIDDLE_EAST, ()),
    "Saudi Arabia": (_MIDDLE_EAST, ()),
    "United Arab Emirates": (_MIDDLE_EAST, ("UAE",)),
    "Egypt": ((*_AFRICA, "Middle East"), ()),
    "Ethiopia": (_AFRICA, ()),
    "Ghana": (_AFRICA, ()),
    "Kenya": (_AFRICA, ()),
    "Morocco": (_AFRICA, ()),
    "Nigeria": (_AFRICA, ()),
    "Rwanda": (_AFRICA, ()),
    "South Africa": (_AFRICA, ()),
    "Tunisia": (_AFRICA, ()),
    "Uganda": (_AFRICA, ()),
}


def _pattern(names: Iterable[str], flags: re.RegexFlag = re.NOFLAG) -> re.Pattern[str]:
    longest_first = sorted(names, key=len, reverse=True)  # "northern ireland" before "ireland"
    return re.compile(rf"(?<!\w)(?:{'|'.join(map(re.escape, longest_first))})(?!\w)", flags)


def _name_table() -> dict[str, str]:
    """Every name a posting may use, lower case, and the country or area it means."""
    table = dict.fromkeys(WORLDWIDE, "worldwide")
    for area, names in AREAS.items():
        table |= dict.fromkeys(names, area)
    for country, (_, others) in COUNTRIES.items():
        table |= dict.fromkeys([country.lower(), *(o.lower() for o in others)], country)
    return table


NAMES = _name_table()
# These only count in capitals, so that "join us" isn't the United States.
CODES = {"US", "UK"}
_WORDS = _pattern((n for n in NAMES if n.upper() not in CODES), re.IGNORECASE)
_CODES = _pattern(CODES)
_REMOTE = _pattern(
    (
        "remote", "remotely", "anywhere", "distributed", "work from home", "work-from-home",
        "wfh", "home office", "homeoffice", "home-office", "home-based", "home based",
        "location independent", "location-independent", "work from wherever",
    ),
    re.IGNORECASE,
)  # fmt: skip
_ON_SITE = _pattern(
    ("onsite", "on-site", "on site", "in office", "in-office", "office-based", "hybrid"),
    re.IGNORECASE,
)


def countries(text: str) -> list[str]:
    """The countries in a comma-separated list, as named in COUNTRIES.

    Raises ValueError for names it doesn't know, or that are areas rather than countries.
    """
    found: list[str] = []
    unknown: list[str] = []
    for name in filter(None, (part.strip() for part in text.split(","))):
        country = NAMES.get(name.lower())
        (found if country in COUNTRIES else unknown).append(country or name)
    if unknown:
        raise ValueError(f"Unknown countries: {', '.join(unknown)}")
    return list(dict.fromkeys(found))


def places(text: str) -> set[str]:
    """The countries and areas a text names, and "worldwide" for words such as "anywhere"."""
    text = text.replace("U.S.A.", "USA").replace("U.S.", "US").replace("U.K.", "UK")
    text = text.replace("E.U.", "EU")
    found = {NAMES[m.lower()] for m in _WORDS.findall(text)}
    return found | {NAMES[m.lower()] for m in _CODES.findall(text)}


def open_to(home: Collection[str]) -> set[str]:
    """The places that, when a posting names them, include someone living in one of `home`."""
    return {"worldwide", *home, *(area for country in home for area in COUNTRIES[country][0])}


def left_out(posting: Posting, home: Collection[str]) -> str | None:
    """Why a posting can't be a remote role open to someone in `home`, or None if it may be."""
    where = f"{posting.title} | {posting.location}"
    # A project portal's share, as in "80% remote": the rest is in the client's office.
    if posting.remote_share is not None and posting.remote_share < 100:
        return "not remote"
    # A board's own field outranks its text, where a hybrid role's description often says
    # "remote" for the days at home.
    if posting.work_mode in ("hybrid", "onsite"):
        return "not remote"
    if (
        not posting.remote
        and posting.work_mode != "remote"
        and (
            not _REMOTE.search(f"{where} {posting.description}")
            or (_ON_SITE.search(where) and not _REMOTE.search(where))
        )
    ):
        return "not remote"
    # The description isn't read for places. Where a posting names only other places, the ones in
    # its description are about something else: "anywhere in Poland", "a global leader", a
    # privacy notice for the European Economic Area, "the EU AI Act".
    named = places(where)
    if named and not named & open_to(home):
        return "remote only from elsewhere"
    return None
