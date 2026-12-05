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


def company_key(name: str) -> str:
    """Ignores legal forms and notes in brackets: "Acme (Rockets) Ltd." is "acme"."""
    words = _words(re.sub(r"\(.*?\)", " ", name)) or _words(name)
    while len(words) > 1 and words[-1] in LEGAL_FORMS:
        words.pop()
    return "".join(words)


def title_key(title: str) -> str:
    return " ".join(_words(title))
