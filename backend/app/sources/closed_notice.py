import re

JOB = r"\b(?:applications|job|listing|position|posting|requisition|role|vacancy|this opportunity)"
SEEN = r"(?: you(?:['’]re| are| were)? (?:looking for|trying to \w+|requested|selected))?"  # noqa: RUF001
TAKING = r"(?:accepting|considering|receiving|reviewing|taking)"
NOTICES = re.compile(
    "|".join(
        [
            # "This position has been filled", but not "filled with" or "closed-loop"
            rf"{JOB}{SEEN} (?:are|has|have|is|was)(?: already| been| now| since)*"
            r" (?:closed|expired|filled|removed)\b(?!-| from| loop| out| source| with)",
            # A heading, so the next word is not part of the same sentence
            rf"{JOB} (?:closed|expired|filled)\b(?!-|(?-i: [a-z]))",
            rf"{JOB}{SEEN}(?: are| is)? no longer (?:active|available|exists?|listed|open)\b(?!-)",
            r"\bapplication (?:deadline|period|window) (?:has|is)(?: now)? (?:closed|ended|passed)",
            # Many open postings are "not accepting applications from agencies"
            rf"\b(?:no longer|not|not currently|stopped) {TAKING}(?: any| further| more| new)*"
            r" (?:applicants|applications|candidates)\b"
            r"(?! (?:by|from|outside|sent|submitted|that|through|via|who|with|without)\b)",
        ]
    ),
    re.IGNORECASE,
)
# "Open until the position is filled" says nothing about today.
CONDITION = re.compile(
    r"\b(?:after|before|if|once|soon as|unless|until|when|whether)(?: \w+)? $", re.IGNORECASE
)


def says_closed(text: str) -> bool:
    text = " ".join(text.split())
    return any(not CONDITION.search(text[: n.start()]) for n in NOTICES.finditer(text))
