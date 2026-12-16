"""Decides when two companies or job titles are the same, despite how they are written."""

import re
import unicodedata

LEGAL_FORMS = {
    "ab", "ag", "as", "bv", "co", "corp", "gmbh", "inc", "limited", "llc", "ltd", "oy", "plc",
    "sa", "sarl", "sl", "srl",
}  # fmt: skip


def _words(text: str) -> list[str]:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.findall(r"[a-z0-9+#]+", plain)


def _without_notes(name: str) -> str:
    r"""Each note in brackets as a space, up to the first ")" on its line.

    The same as re.sub(r"\(.*?\)", " ", name), whose time grows with the square of the length,
    so that a name sent as a long run of "(" could take minutes.
    """
    lines = []
    for line in name.split("\n"):
        kept, start = [], 0
        while (opening := line.find("(", start)) >= 0 and (end := line.find(")", opening)) >= 0:
            kept.append(line[start:opening])
            start = end + 1
        kept.append(line[start:])
        lines.append(" ".join(kept))
    return "\n".join(lines)


def company_key(name: str) -> str:
    """Ignores legal forms and notes in brackets: "Acme (Rockets) Ltd." is "acme"."""
    words = _words(_without_notes(name)) or _words(name)
    while len(words) > 1 and words[-1] in LEGAL_FORMS:
        words.pop()
    return "".join(words)


def title_key(title: str) -> str:
    return " ".join(_words(title))
