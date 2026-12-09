"""Companies: the ones saved and the ones that only appear on jobs, what their jobs say about
them, renaming and deleting them, and reading their websites for a logo and summary."""

import io
import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from html.parser import HTMLParser
from statistics import median
from urllib.parse import urljoin

import httpx
from PIL import Image, UnidentifiedImageError
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.models import Company, Job, Run, now
from app.sources import plain_text
from app.sources.posting_check import UnsafeUrl, fetch_public

log = logging.getLogger(__name__)

# Statuses that show the company answered an application. "not_proceeding" is the candidate's
# own decision, and "ghosted" is the lack of an answer.
REPLIES = ("screening", "interviewing", "offer", "rejected")
NO_REPLY_YET = ("applied",)

MAX_HOME_PAGE_BYTES = 2_000_000
MAX_ICON_BYTES = 1_000_000
# Pillow decodes the image in full, so refuse anything larger before it does.
MAX_ICON_PIXELS = 2048 * 2048
LOGO_SIZE = 128
# Formats Pillow can read that hold only pixels. SVG, which can hold scripts, isn't one.
ICON_FORMATS = ("PNG", "JPEG", "GIF", "WEBP", "ICO", "BMP")
SUMMARY_LENGTH = 600


# --- Listing ----------------------------------------------------------------------------------


@dataclass
class Listed:
    key: str
    name: str
    company: Company | None
    has_logo: bool = False
    jobs: int = 0
    open_postings: int = 0
    applications: int = 0


def list_companies(db: Session, user_id: int) -> list[Listed]:
    """Every saved company, and every company that so far only appears on jobs, by name."""
    saved = db.execute(select(Company, Company.logo.is_not(None)).where(Company.user_id == user_id))
    listed = {c.name_key: Listed(c.name_key, c.name, c, has_logo=logo) for c, logo in saved}
    applied = Job.application_status.not_in(("new", "interested"))
    counts = db.execute(
        select(
            Job.company_key,
            func.max(Job.company),  # any of the ways its jobs write the name
            func.count(),
            func.count().filter(Job.posting_status != "removed"),
            func.count().filter(applied),
        )
        .where(Job.user_id == user_id)
        .group_by(Job.company_key)
    )
    for key, name, jobs, open_postings, applications in counts:
        entry = listed.setdefault(key, Listed(key, name, None))
        entry.jobs, entry.open_postings, entry.applications = jobs, open_postings, applications
    return sorted(listed.values(), key=lambda c: c.name.lower())


def company_jobs(db: Session, user_id: int, key: str) -> list[Job]:
    return list(
        db.scalars(
            select(Job)
            .where(Job.user_id == user_id, Job.company_key == key)
            .order_by(Job.created_at.desc())
        )
    )


# --- Statistics -------------------------------------------------------------------------------


@dataclass
class Stats:
    jobs: int
    open_postings: int
    removed_postings: int
    # Days from posting (or from when it was found) to when the app saw it gone.
    days_live_median: float | None
    days_live_known: int
    open_days_median: float | None  # how long the open postings have been up so far
    applications: int
    replies: int
    reply_days_median: float | None
    waiting: int  # applied, with no answer yet
    ghosted: int


def _start(job: Job) -> date:
    found = [e.occurred_at.date() for e in job.events if e.type == "found"]
    return job.posted_on or min(found, default=job.created_at.date())


def _days_live(job: Job) -> int | None:
    removals = [e.occurred_at.date() for e in job.events if e.type == "posting_removed"]
    if job.posting_status != "removed" or not removals:
        return None
    days = (max(removals) - _start(job)).days
    return days if days >= 0 else None


def _reply_days(job: Job) -> float | None:
    """Days from applying to the first answer, from the job's timeline."""
    events = sorted(job.events, key=lambda e: e.occurred_at)
    applied = next((e for e in events if e.type == "applied"), None)
    if not applied:
        return None
    reply = next(
        (e for e in events if e.type in REPLIES and e.occurred_at >= applied.occurred_at), None
    )
    if not reply:
        return None
    return round((reply.occurred_at - applied.occurred_at).total_seconds() / 86400, 1)


def _median(values: list[float]) -> float | None:
    return round(median(values), 1) if values else None


def stats(jobs: list[Job], today: date) -> Stats:
    live = [d for j in jobs if (d := _days_live(j)) is not None]
    still_open = [(today - _start(j)).days for j in jobs if j.posting_status != "removed"]
    applied = [j for j in jobs if any(e.type == "applied" for e in j.events)]
    replies = [r for j in applied if (r := _reply_days(j)) is not None]
    return Stats(
        jobs=len(jobs),
        open_postings=len(still_open),
        removed_postings=sum(j.posting_status == "removed" for j in jobs),
        days_live_median=_median([float(d) for d in live]),
        days_live_known=len(live),
        open_days_median=_median([float(max(d, 0)) for d in still_open]),
        applications=len(applied),
        replies=len(replies),
        reply_days_median=_median(replies),
        waiting=sum(j.application_status in NO_REPLY_YET for j in applied),
        ghosted=sum(j.application_status == "ghosted" for j in applied),
    )


# --- Renaming and deleting --------------------------------------------------------------------


class NameTaken(Exception):
    pass


def rename_jobs(db: Session, user_id: int, old_key: str, new_key: str, new_name: str) -> int:
    """Moves a company's jobs to its new name. Refuses when the new name is another company's,
    or when a job there has the same title, rather than merging them."""
    if db.scalar(select(Company.id).where(Company.user_id == user_id, Company.name_key == new_key)):
        raise NameTaken("Another company already has this name")
    titles: defaultdict[str, int] = defaultdict(int)
    for key in db.scalars(
        select(Job.title_key).where(Job.user_id == user_id, Job.company_key.in_((old_key, new_key)))
    ):
        titles[key] += 1
    if clash := next((t for t, n in titles.items() if n > 1), None):
        raise NameTaken(f"Both names have a job titled like “{clash}”")
    result = db.execute(
        update(Job)
        .where(Job.user_id == user_id, Job.company_key == old_key)
        .values(company=new_name, company_key=new_key, updated_at=now())
    )
    return result.rowcount  # type: ignore[attr-defined]


def delete_jobs(db: Session, user_id: int, key: str) -> int:
    result = db.execute(delete(Job).where(Job.user_id == user_id, Job.company_key == key))
    return result.rowcount  # type: ignore[attr-defined]


# --- Reading the website ----------------------------------------------------------------------


class _HomePage(HTMLParser):
    """The description and icons a home page declares in its head."""

    def __init__(self) -> None:
        super().__init__()
        self.descriptions: dict[str, str] = {}
        self.icons: list[tuple[int, str]] = []  # (preference, link)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k.lower(): v or "" for k, v in attrs}
        if tag == "meta":
            name = (a.get("name") or a.get("property") or "").lower()
            if name in ("description", "og:description") and a.get("content"):
                self.descriptions.setdefault(name, a["content"])
        elif tag == "link" and a.get("href"):
            rel = set(a.get("rel", "").lower().split())
            if rel & {"apple-touch-icon", "apple-touch-icon-precomposed"}:
                self.icons.append((0, a["href"]))
            elif "icon" in rel and "mask-icon" not in rel:
                sizes = [
                    int(n)
                    for n in a.get("sizes", "").lower().replace("x", " ").split()
                    if n.isdigit()
                ]
                self.icons.append((1 if max(sizes, default=0) >= 64 else 2, a["href"]))


def read_home_page(markup: str, page_url: str) -> tuple[str | None, list[str]]:
    """The page's own description, and its icons' links, best first."""
    page = _HomePage()
    page.feed(markup)
    page.close()
    text = page.descriptions.get("description") or page.descriptions.get("og:description")
    summary = plain_text(text)[:SUMMARY_LENGTH].strip() if text else None
    links = [urljoin(page_url, href) for _, href in sorted(page.icons, key=lambda i: i[0])]
    links.append(urljoin(page_url, "/favicon.ico"))
    return summary or None, list(dict.fromkeys(links))


def make_logo(data: bytes) -> bytes:
    """A small PNG drawn from an image fetched from the web. Raises ValueError for anything that
    isn't a plain picture. Only these pixels are kept, never the file as it came."""
    try:
        with Image.open(io.BytesIO(data), formats=ICON_FORMATS) as image:
            # An icon file holds several sizes, and Pillow opens the largest.
            if image.width * image.height > MAX_ICON_PIXELS:
                raise ValueError("The image is too large")
            picture = image.convert("RGBA")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        raise ValueError(f"Not an image the app can use: {e}") from e
    picture.thumbnail((LOGO_SIZE, LOGO_SIZE))
    out = io.BytesIO()
    picture.save(out, format="PNG")
    return out.getvalue()


def _fetch_logo(links: list[str]) -> bytes | None:
    for link in links:
        try:
            status, _, data, _ = fetch_public(link, MAX_ICON_BYTES)
            if status == 200 and len(data) < MAX_ICON_BYTES:
                return make_logo(data)
        except (httpx.HTTPError, UnsafeUrl, ValueError) as e:
            log.info("No logo from %s: %r", link, e)
    return None


def read_website(db: Session, run: Run) -> None:
    """Fills in a company's logo, and its summary when it has none, from its home page."""
    company = db.get(Company, run.company_id) if run.company_id else None
    if not company:
        raise ValueError("The company was deleted")
    if not run.url:
        raise ValueError("The company has no website")
    status, final_url, body, encoding = fetch_public(run.url, MAX_HOME_PAGE_BYTES)
    if status >= 400:
        raise ValueError(f"The website answered {status}")
    summary, icons = read_home_page(body.decode(encoding or "utf-8", "replace"), final_url)
    logo = _fetch_logo(icons)
    done = []
    if logo:
        company.logo = logo
        done.append("Logo saved.")
    else:
        done.append("No logo found.")
    if summary and not company.summary:
        company.summary = summary
        done.append("Summary taken from the website.")
    elif not summary:
        done.append("The website has no description.")
    company.website_read_at = now()
    run.summary = " ".join(done)
