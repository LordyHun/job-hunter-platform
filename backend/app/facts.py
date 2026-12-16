"""What a job's facts may say: what the posting says, the same for any reader.

The AI also knows how the candidate can be hired and where they live, for judging whether a role is
open to them. Without these rules that ended up in the facts, such as "Full-time employee; B2B
contracting from Portugal not specified".
"""

import re

FACT_RULES = """\
- remote_rules, contract_type and the pay notes are facts about the posting, written the same \
for any reader: "Full-time employee", "Remote in the EU and the UK". Leave out what the posting \
doesn't say, instead of noting that it is unspecified or unverified. Don't mention the \
candidate, how they can be hired or whether their country is covered. When a posting lists \
countries, give the whole list or its region, and don't single one out."""
CONTRACT = "The kind of contract the posting offers, such as Permanent. Null if it doesn't say"

_UNSTATED = re.compile(
    r"(?:\bnot|n['’])t?(?: \w+)? (?:specif\w+|stated?|verif\w+|mention\w*|disclos\w+|clear"  # noqa: RUF001
    r"|confirmed|given|say|indicated?)\b"
    r"|\bun(?:specified|stated|clear|known|verified|disclosed|confirmed)\b",
    re.IGNORECASE,
)


def stated(value: str | None) -> str | None:
    """A contract type without the parts that only say what the posting leaves out: "Employee;
    contract terms not specified" is "Employee". None if nothing is left."""
    text = " ".join((value or "").split())
    if not _UNSTATED.search(text):
        return text or None
    text = re.sub(r" ?\([^()]*\)", lambda m: "" if _UNSTATED.search(m[0]) else m[0], text)
    # Each part after the first comes with the separator before it, so the rest stays as it was.
    parts = re.split(r"(?=[;,.] | [-–—] )", text)  # noqa: RUF001
    kept = "".join(part for part in parts if not _UNSTATED.search(part)).strip(" ;,.-–—")  # noqa: RUF001
    return kept[:1].upper() + kept[1:] or None
