"""Reads the schema.org JobPosting that many job sites add to their pages for search engines."""

import json
import re
from typing import Any

from app.sources import Posting, pay_range, plain_text, to_datetime

JSON_LD = re.compile(
    r"<script[^>]*type\s*=\s*[\"']?application/ld\+json[^>]*>(.*?)</script>",
    re.IGNORECASE | re.DOTALL,
)


def job_posting_data(markup: str) -> dict[str, Any] | None:
    """The page's schema.org JobPosting, which many job sites add for search engines."""
    for script in JSON_LD.findall(markup):
        try:
            data = json.loads(script)
        except ValueError:
            continue
        if found := _find_job_posting(data):
            return found
    return None


def _find_job_posting(data: Any) -> dict[str, Any] | None:
    if isinstance(data, list):
        return next(filter(None, map(_find_job_posting, data)), None)
    if not isinstance(data, dict):
        return None
    kinds = data.get("@type")
    if "JobPosting" in (kinds if isinstance(kinds, list) else [kinds]):
        return data
    return _find_job_posting(data.get("@graph"))


def structured_posting(data: dict[str, Any], url: str) -> tuple[Posting, str]:
    organization = data.get("hiringOrganization")
    company = organization.get("name") if isinstance(organization, dict) else organization
    contract = data.get("employmentType")
    contract = ", ".join(map(str, contract)) if isinstance(contract, list) else contract
    posting = Posting(
        source="Added by you",
        company=plain_text(str(company or "")),
        title=plain_text(str(data.get("title") or "")),
        url=url,
        location=_places(data),
        salary=_pay(data.get("baseSalary")),
        description=plain_text(str(data.get("description") or "")),
        published_at=to_datetime(data.get("datePosted")) if data.get("datePosted") else None,
    )
    return posting, plain_text(str(contract or "")).replace("_", " ").lower()


def _places(data: dict[str, Any]) -> str:
    places = [
        _place(item)
        for key in ("jobLocation", "applicantLocationRequirements")
        for item in _as_list(data.get(key))
    ]
    remote = str(data.get("jobLocationType") or "").upper() == "TELECOMMUTE"
    return "; ".join(dict.fromkeys(filter(None, [*places, "Remote" if remote else ""])))


def _as_list(value: Any) -> list:
    return value if isinstance(value, list) else [value] if value else []


def _place(item: Any) -> str:
    if not isinstance(item, dict):
        return plain_text(str(item or ""))
    address = item.get("address")
    if not isinstance(address, dict):
        return plain_text(str(item.get("name") or address or ""))
    parts = [address.get(k) for k in ("addressLocality", "addressRegion", "addressCountry")]
    names = [p.get("name") if isinstance(p, dict) else p for p in parts]
    return ", ".join(dict.fromkeys(plain_text(str(n)) for n in names if n))


def _pay(salary: Any) -> str:
    if not isinstance(salary, dict):
        return ""
    value = salary.get("value")
    if isinstance(value, dict):
        low, high = value.get("minValue") or value.get("value"), value.get("maxValue")
        unit = str(value.get("unitText") or "").lower()
    else:
        low, high, unit = value, None, ""
    try:
        return pay_range(low, high, salary.get("currency"), unit)
    except TypeError, ValueError:
        return ""
