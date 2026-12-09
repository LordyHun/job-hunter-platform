"""Pay as numbers: the advertised range, its value in euros per year, and how well it fits the
user's expectations.

A posting's pay is kept as it was advertised (a minimum and a maximum, a currency and a period)
and also as euros per year, so that jobs can be compared. Remarks such as "plus equity" go in
pay notes. Euros come from the European Central Bank's reference rates, which are published for
information, as they are used here.
"""

import logging
import re
import time
from dataclasses import dataclass
from typing import Literal, get_args
from xml.etree import ElementTree

import httpx
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import Job
from app.sources import FETCH_SECONDS, HEADERS, too_slow
from app.time_limits import time_limit

log = logging.getLogger(__name__)

Period = Literal["year", "month", "week", "day", "hour"]
PERIODS: tuple[Period, ...] = get_args(Period)
# Working days in a year, as decided in issue 28: a day rate counts 220 days, an hour 8 hours.
PER_YEAR: dict[str, float] = {"year": 1, "month": 12, "week": 44, "day": 220, "hour": 220 * 8}
NOTES_LENGTH = 500

RATES_URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
RATES_SECONDS = 12 * 60 * 60  # the ECB publishes once each working day
RETRY_SECONDS = 15 * 60  # after a failure, so that every job saved doesn't wait for the ECB


@dataclass(frozen=True)
class Pay:
    """An advertised range. A single figure has the same minimum and maximum."""

    minimum: int
    maximum: int
    currency: str  # ISO 4217, such as EUR
    period: Period

    @classmethod
    def of(
        cls, low: float | None, high: float | None, currency: str | None, period: str | None
    ) -> Pay | None:
        """A range from figures that may be missing or the wrong way round, else None."""
        amounts = sorted(round(a) for a in (low, high) if a is not None and a > 0)
        currency = (currency or "").strip().upper()
        if not amounts or not re.fullmatch(r"[A-Z]{3}", currency) or period not in PERIODS:
            return None
        return cls(amounts[0], amounts[-1], currency, period)

    def text(self) -> str:
        """Such as "USD 60,000 - 75,000 per year"."""
        amounts = " - ".join(dict.fromkeys(f"{a:,}" for a in (self.minimum, self.maximum)))
        return f"{self.currency} {amounts} per {self.period}"


# --- Reading pay from text ------------------------------------------------------------------

SYMBOLS = {
    "€": "EUR", "£": "GBP", "us$": "USD", "ca$": "CAD", "c$": "CAD", "au$": "AUD", "a$": "AUD",
    "nz$": "NZD", "s$": "SGD", "hk$": "HKD", "$": "USD", "chf": "CHF", "zł": "PLN", "zl": "PLN",
    "ft": "HUF", "₹": "INR", "r$": "BRL",
}  # fmt: skip
CODES = {
    "EUR", "USD", "GBP", "CHF", "CAD", "AUD", "NZD", "SGD", "HKD", "JPY", "CZK", "DKK", "HUF",
    "PLN", "RON", "SEK", "NOK", "ISK", "TRY", "BRL", "CNY", "IDR", "ILS", "INR", "KRW", "MXN",
    "MYR", "PHP", "THB", "ZAR",
}  # fmt: skip
PERIOD_WORDS: list[tuple[str, Period]] = [
    (r"year|yearly|annual(?:ly)?|annum|yr|p\.?\s?a\.?", "year"),
    (r"month|monthly|mo|mth", "month"),
    (r"week|weekly|wk", "week"),
    (r"day|daily|diem", "day"),
    (r"hour|hourly|hr|h", "hour"),
]
_SYMBOL = "|".join(re.escape(s) for s in sorted(SYMBOLS, key=len, reverse=True))
CURRENCY = re.compile(rf"\b(?:{'|'.join(CODES)})\b|(?<![a-z])(?:{_SYMBOL})", re.IGNORECASE)
# A figure such as 60000, 60,000, 60.000, 60 000, 60k or 1.2m.
AMOUNT = re.compile(
    r"(?<![\w.,])(\d{1,3}(?:[,.\s\u00a0\u202f']\d{3})+|\d+)([.,]\d{1,2})?(?:\s?([km])\b)?(?![\w%])",
    re.IGNORECASE,
)
RANGE_JOIN = re.compile(r"^\s*(?:-|\u2013|\u2014|to|and|bis|a)\s*$", re.IGNORECASE)
# What a posting's pay text may hold besides the figures, without being a remark.
PLAIN_WORDS = re.compile(
    r"\b(?:per|a|an|the|to|and|gross|base|salary|pay|compensation|range|of|ote|rate|"
    rf"{'|'.join(p for p, _ in PERIOD_WORDS)})\b|[^a-z]",
    re.IGNORECASE,
)


def parse_pay(text: str | None) -> Pay | None:
    """The pay a text advertises, such as "€60k-75k a year" or "USD 400 - 500 (daily)".

    Several ranges, one per place, are separated by ";" or lines: the one in euros wins, else
    the first. Text without a currency, or without a figure, is not pay. Without a period, the
    size of the figures says which it is.
    """
    found = [pay for part in re.split(r"[;\n]", text or "") if (pay := _parse_part(part))]
    return next((p for p in found if p.currency == "EUR"), found[0] if found else None)


def is_only_pay(text: str) -> bool:
    """Whether the text says nothing besides its figures, so it needs no pay notes."""
    without = AMOUNT.sub(" ", CURRENCY.sub(" ", text))
    return not PLAIN_WORDS.sub("", without)


def _parse_part(text: str) -> Pay | None:
    currency = CURRENCY.search(text)
    if not currency:
        return None
    code = currency.group().upper()
    code = code if code in CODES else SYMBOLS[currency.group().lower()]
    amounts = list(AMOUNT.finditer(text))
    # The first figure next to a currency, so that "1 - 2 years, $90k" means $90k.
    marks = [m.span() for m in CURRENCY.finditer(text)]
    near = [
        i
        for i, a in enumerate(amounts)
        if any(-1 <= a.start() - end <= 2 or -1 <= start - a.end() <= 2 for start, end in marks)
    ]
    if not near:
        return None
    start = near[0]
    if start and _joined(text, amounts[start - 1], amounts[start]):  # as in "60k-75k EUR"
        start -= 1
    amounts = amounts[start:]
    first = amounts[0]
    values = [_amount(first)]
    if len(amounts) > 1 and _joined(text, first, amounts[1]):
        values.append(_amount(amounts[1]))
        # "60-75k": the k of the second figure counts for both.
        if amounts[1].group(3) and not first.group(3) and values[0] < 1000:
            values[0] *= 1000 if amounts[1].group(3).lower() == "k" else 1_000_000
    if not all(values):
        return None
    return Pay.of(min(values), max(values), code, _period(text, max(values)))


def _joined(text: str, first: re.Match[str], second: re.Match[str]) -> bool:
    """Whether two figures make a range, as in "60,000 - 75,000" or "$60k to $75k"."""
    return bool(RANGE_JOIN.match(CURRENCY.sub("", text[first.end() : second.start()])))


def _amount(match: re.Match[str]) -> float:
    digits = re.sub(r"[^\d]", "", match.group(1))
    value = float(digits + "." + match.group(2)[1:]) if match.group(2) else float(digits)
    unit = (match.group(3) or "").lower()
    return value * {"k": 1000, "m": 1_000_000}.get(unit, 1)


def _period(text: str, amount: float) -> Period:
    for words, period in PERIOD_WORDS:
        if re.search(rf"(?:\b|/)(?:{words})\b", text, re.IGNORECASE):
            return period
    if amount >= 20_000:
        return "year"
    if amount >= 2_000:
        return "month"
    return "day" if amount >= 200 else "hour"


# --- Euros per year ---------------------------------------------------------------------------


@dataclass
class _Rates:
    per_euro: dict[str, float]
    fetched_at: float = 0.0
    tried_at: float = 0.0


_rates = _Rates({})


def fetch_rates() -> dict[str, float]:
    """Units of each currency for one euro, from the ECB's latest reference rates."""
    with time_limit(FETCH_SECONDS, too_slow()):
        response = httpx.get(RATES_URL, headers=HEADERS, timeout=30)
    response.raise_for_status()
    root = ElementTree.fromstring(response.content)  # noqa: S314 (see sources.get_items)
    rates = {
        cube.attrib["currency"]: float(cube.attrib["rate"])
        for cube in root.iter()
        if str(cube.tag).endswith("Cube") and "currency" in cube.attrib
    }
    if not rates:
        raise ValueError("The ECB's answer had no rates")
    return rates


def rates() -> dict[str, float]:
    """The ECB's rates, read at most twice a day. The last ones read stay in use while it can't
    be reached, and none are known until it has been reached once."""
    moment = time.monotonic()
    fresh = _rates.fetched_at and moment - _rates.fetched_at < RATES_SECONDS
    recently_tried = _rates.tried_at and moment - _rates.tried_at < RETRY_SECONDS
    if not fresh and not recently_tried:
        _rates.tried_at = moment
        try:
            _rates.per_euro, _rates.fetched_at = fetch_rates(), moment
        except (httpx.HTTPError, ValueError, KeyError, ElementTree.ParseError) as e:
            log.warning("Could not read the ECB's exchange rates: %r", e)
    return {"EUR": 1.0, **_rates.per_euro}


def euros_per_year(pay: Pay) -> tuple[int, int] | None:
    """The range in euros per year, or None while the currency's rate isn't known."""
    per_euro = 1.0 if pay.currency == "EUR" else rates().get(pay.currency)
    if not per_euro:
        return None
    factor = PER_YEAR[pay.period] / per_euro
    return round(pay.minimum * factor), round(pay.maximum * factor)


# --- On a job ---------------------------------------------------------------------------------


def job_pay(job: Job) -> Pay | None:
    return Pay.of(job.pay_minimum, job.pay_maximum, job.pay_currency, job.pay_period)


def set_pay(job: Job, pay: Pay | None) -> None:
    """Saves the advertised range, with its value in euros per year when the rate is known."""
    job.pay_minimum = pay.minimum if pay else None
    job.pay_maximum = pay.maximum if pay else None
    job.pay_currency = pay.currency if pay else None
    job.pay_period = pay.period if pay else None
    euros = euros_per_year(pay) if pay else None
    job.pay_minimum_eur, job.pay_maximum_eur = euros or (None, None)


def set_pay_text(job: Job, text: str | None) -> None:
    """Saves pay that is only known as text: its figures if it has any, and the text itself as
    pay notes unless it says nothing besides them."""
    text = " ".join((text or "").split())
    pay = parse_pay(text)
    if pay:
        set_pay(job, pay)
    if text and not (pay and is_only_pay(text)):
        job.pay_notes = text[:NOTES_LENGTH]


def convert_missing(db: Session, user_id: int) -> int:
    """Puts a value in euros on jobs whose currency's rate wasn't known when they were saved.
    Returns how many it converted."""
    jobs = db.scalars(
        select(Job).where(
            Job.user_id == user_id,
            Job.pay_minimum.is_not(None),
            or_(Job.pay_minimum_eur.is_(None), Job.pay_maximum_eur.is_(None)),
        )
    ).all()
    converted = 0
    for job in jobs:
        if (pay := job_pay(job)) and (euros := euros_per_year(pay)):
            job.pay_minimum_eur, job.pay_maximum_eur = euros
            converted += 1
    return converted


# --- Pay fit --------------------------------------------------------------------------------


def midpoint(job: Job) -> float | None:
    if job.pay_minimum_eur is None or job.pay_maximum_eur is None:
        return None
    return (job.pay_minimum_eur + job.pay_maximum_eur) / 2


def pay_fit(job: Job, minimum: int | None, target: int | None) -> int | None:
    """0 to 100, from the midpoint of the job's range in euros per year: 100 at or above the
    target, 0 below the minimum, and in a straight line between. None when the job's pay or both
    expectations are unknown. With only one of them, it is 100 or 0."""
    middle = midpoint(job)
    low, high = minimum or target, target or minimum
    if middle is None or low is None or high is None:
        return None
    if middle >= high:
        return 100
    if middle < low:
        return 0
    return round(100 * (middle - low) / (high - low))


def below_minimum(job: Job, minimum: int | None) -> bool:
    middle = midpoint(job)
    return bool(minimum and middle is not None and middle < minimum)


# --- From an AI's answer ----------------------------------------------------------------------


# OpenAI's strict mode needs every field, so unknowns are null. The docstring is the schema's
# description, which the AI reads.
class PayAnswer(BaseModel):
    """The pay the posting publishes. Never estimate it: use null for what isn't published."""

    model_config = ConfigDict(extra="forbid")

    low: float | None = Field(description="The lowest published figure. Null if none")
    high: float | None = Field(description="The highest published figure. Null if none")
    currency: str | None = Field(description="ISO 4217 code, such as EUR or USD")
    period: Period | None = Field(description="What one figure pays for")
    notes: str | None = Field(
        description="Anything else said about pay, such as bonus or equity. Null if nothing"
    )

    def pay(self) -> Pay | None:
        return Pay.of(self.low, self.high, self.currency, self.period)

    def remarks(self) -> str | None:
        """The notes, with any figures that weren't complete enough to be a range."""
        figures = [f"{a:,.0f}" for a in (self.low, self.high) if a]
        loose = "" if self.pay() or not figures else " - ".join(dict.fromkeys(figures))
        if loose:
            loose = " ".join(
                filter(None, [self.currency, loose, self.period and f"per {self.period}"])
            )
        text = "; ".join(filter(None, [loose, " ".join((self.notes or "").split())]))
        return text[:NOTES_LENGTH] or None

    def is_empty(self) -> bool:
        return not (self.pay() or self.remarks())


def save_answer(job: Job, answer: PayAnswer) -> None:
    """Saves what the AI found, never replacing known pay with unknown."""
    if pay := answer.pay():
        set_pay(job, pay)
    if remarks := answer.remarks():
        job.pay_notes = remarks


def pay_text(job: Job) -> str | None:
    """Such as "USD 60,000 - 75,000 per year; plus equity", for the timeline and prompts."""
    pay = job_pay(job)
    return "; ".join(filter(None, [pay.text() if pay else None, job.pay_notes])) or None
