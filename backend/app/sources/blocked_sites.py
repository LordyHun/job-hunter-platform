"""Sites whose terms forbid automated access. The app never opens them and tells the AI not to."""

from urllib.parse import urlsplit

# lnkd.in is LinkedIn's link shortener. Subdomains of each are blocked too.
BLOCKED_DOMAINS = ("linkedin.com", "lnkd.in", "levels.fyi")


def is_blocked(url: str | None) -> bool:
    try:
        host = urlsplit(url or "").hostname or ""
    except ValueError:  # not a link at all
        return False
    host = host.rstrip(".")
    return any(host == domain or host.endswith(f".{domain}") for domain in BLOCKED_DOMAINS)
