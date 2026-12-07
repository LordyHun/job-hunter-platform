"""The detailed profile, kept in cv-gen's format: reading, checking, importing and exporting it.

cv-gen (github.com/LordyHun/cv-gen) keeps a candidate in three kinds of JSON file: main.json,
one file per past job, and role files that pick which highlights and bullet points go on a CV.
Here they live in the cv_profiles, cv_jobs and cv_roles tables, and every change is checked by
cv-gen's own validator, so the format has one definition.

Contact details are kept apart and are only read to make a PDF. Nothing here that builds text
for an AI may read them.
"""

import copy
import io
import json
import re
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from cv_generator.profiles import ITEM_ID_PATTERN, ProfileError, RoleProfile, role_profile_from_data
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CvJob, CvProfile, CvRole, User

CONTACT_FIELDS = ("name", "address", "phone", "email", "links")
# cv-gen's bundled stylesheets. Its plain style is used when a template names none.
STYLES = ("portfolio", "portfolio-green")
MAX_IMPORT_BYTES = 5_000_000
# What only rendering needs. Placeholders stand in while checking a profile without contacts.
_PLACEHOLDER_CONTACT = {"name": "-", "address": "-", "phone": "-", "email": "-", "links": []}
_CHECK_ROLE = {"role": "Check", "pages": [{"number": 1}]}


class ProfileProblem(ValueError):
    """The profile isn't valid cv-gen data. The message says what and where."""


@dataclass
class Profile:
    """A user's whole profile, as cv-gen would read it from files."""

    contact: dict[str, Any] = field(default_factory=dict)
    candidate: dict[str, Any] = field(default_factory=dict)
    jobs: dict[str, dict[str, Any]] = field(default_factory=dict)  # slug -> job file
    hidden: set[str] = field(default_factory=set)
    roles: dict[str, dict[str, Any]] = field(default_factory=dict)  # name -> selection
    styles: dict[str, str | None] = field(default_factory=dict)

    def main(self, with_contact: bool = True) -> dict[str, Any]:
        contact = self.contact if with_contact else {}
        return {"candidate": {**_PLACEHOLDER_CONTACT, **self.candidate, **contact}}

    def visible_jobs(self) -> dict[str, dict[str, Any]]:
        return {slug: job for slug, job in self.jobs.items() if slug not in self.hidden}


def load(db: Session, user: User) -> Profile:
    row = db.scalar(select(CvProfile).where(CvProfile.user_id == user.id))
    jobs = db.scalars(
        select(CvJob).where(CvJob.user_id == user.id).order_by(CvJob.sort_order, CvJob.id)
    ).all()
    roles = db.scalars(select(CvRole).where(CvRole.user_id == user.id).order_by(CvRole.name)).all()
    return Profile(
        contact=dict(row.contact) if row else {},
        candidate=dict(row.candidate) if row else {},
        jobs={job.slug: dict(job.content) for job in jobs},
        hidden={job.slug for job in jobs if job.hidden},
        roles={role.name: dict(role.selection) for role in roles},
        styles={role.name: role.style for role in roles},
    )


def is_compact(profile: Profile, selection: Mapping[str, Any]) -> bool:
    """Whether a CV can be rendered compact, as every CV is when it can.

    cv-gen's compact layout replaces an "Earlier Experience" section with the profile's
    compact_earlier_experience summary, so it needs both.
    """
    return "compact_earlier_experience" in profile.candidate and any(
        is_earlier_experience(page) for page in selection.get("pages", [])[1:]
    )


def is_earlier_experience(page: Mapping[str, Any]) -> bool:
    return str(page.get("section_title") or "").casefold() == "earlier experience"


def exists(db: Session, user: User) -> bool:
    return db.scalar(select(CvProfile.id).where(CvProfile.user_id == user.id)) is not None


def check(profile: Profile) -> None:
    """Raise ProfileProblem unless cv-gen accepts the candidate, every job and every template.

    Templates are checked against the jobs that may go on a CV, so a template can't use a hidden
    job, and a bullet point a template uses can't be deleted.
    """
    if not profile.candidate:
        raise ProfileProblem("The profile has no candidate details yet")
    unknown = set(profile.contact) - set(CONTACT_FIELDS)
    if unknown:
        raise ProfileProblem(f"Unknown contact fields: {', '.join(sorted(unknown))}")
    for slug in profile.jobs:
        if not ITEM_ID_PATTERN.fullmatch(slug):
            raise ProfileProblem(
                f"Invalid job ID {slug!r}: use lowercase letters, digits, '.', '_' and '-'"
            )
    _resolve(_CHECK_ROLE, profile, profile.jobs, "the profile")
    for name, selection in profile.roles.items():
        if profile.styles.get(name) not in (None, *STYLES):
            raise ProfileProblem(f"Unknown style for template '{name}'")
        _resolve(selection, profile, profile.visible_jobs(), f"template '{name}'")


def resolve(profile: Profile, selection: Mapping[str, Any], with_contact: bool) -> RoleProfile:
    """A selection made ready for cv-gen to render. Hidden jobs can't be used."""
    return _resolve(
        selection, profile, profile.visible_jobs(), "the selection", with_contact=with_contact
    )


def _resolve(
    selection: Mapping[str, Any],
    profile: Profile,
    jobs: Mapping[str, Any],
    what: str,
    with_contact: bool = False,
) -> RoleProfile:
    # cv-gen tidies what it checks in place, so it gets copies.
    try:
        return role_profile_from_data(
            copy.deepcopy(dict(selection)),
            copy.deepcopy(profile.main(with_contact)),
            copy.deepcopy(dict(jobs)),
        )
    except ProfileError as e:
        message = (
            str(e)
            .replace("main candidate file data", "the profile")
            .replace("role profile data", what)
        )
        raise ProfileProblem(message) from e


def save(db: Session, user: User, profile: Profile) -> None:
    """Check the whole profile, then replace what is stored. Commits."""
    check(profile)
    row = db.scalar(select(CvProfile).where(CvProfile.user_id == user.id))
    if not row:
        row = CvProfile(user_id=user.id)
        db.add(row)
    row.contact = profile.contact
    row.candidate = profile.candidate

    stored_jobs = {j.slug: j for j in db.scalars(select(CvJob).where(CvJob.user_id == user.id))}
    for order, (slug, content) in enumerate(profile.jobs.items()):
        job = stored_jobs.pop(slug, None) or CvJob(user_id=user.id, slug=slug)
        job.content, job.sort_order, job.hidden = content, order, slug in profile.hidden
        db.add(job)
    for gone in stored_jobs.values():
        db.delete(gone)

    stored_roles = {r.name: r for r in db.scalars(select(CvRole).where(CvRole.user_id == user.id))}
    for name, selection in profile.roles.items():
        role = stored_roles.pop(name, None) or CvRole(user_id=user.id, name=name)
        role.selection = selection
        role.style = profile.styles.get(name)
        db.add(role)
    for gone_role in stored_roles.values():
        db.delete(gone_role)
    db.commit()


# --- Import and export, in cv-gen's folder layout ---------------------------------------------

_JOB_FILE = re.compile(r"jobs/([^/]+)\.json")
_ROLE_FILE = re.compile(r"roles/([^/]+)\.json")
_YEAR = re.compile(r"(19|20)\d\d")
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


@dataclass
class Imported:
    profile: Profile
    notes: list[str]


def from_files(files: Mapping[str, bytes]) -> Imported:
    """Read cv-gen's folder layout: main.json, jobs/*.json and roles/*.json.

    Other files, such as generated PDFs, backups and old CVs, are ignored. Paths are relative
    to the folder, which may also be the only folder inside a zip file.
    """
    files = _strip_top_folder(files)
    if "main.json" not in files:
        raise ProfileProblem("No main.json found. Choose cv-gen's folder with main.json in it")
    notes: list[str] = []
    main = _json(files["main.json"], "main.json")
    candidate = main.get("candidate")
    if not isinstance(candidate, dict):
        raise ProfileProblem("main.json has no 'candidate' object")
    profile = Profile(
        contact={k: candidate[k] for k in CONTACT_FIELDS if k in candidate},
        candidate={k: v for k, v in candidate.items() if k not in CONTACT_FIELDS},
    )

    jobs = {}
    for path, data in files.items():
        if match := _JOB_FILE.fullmatch(path):
            jobs[match[1]] = _json(data, path)
    profile.jobs = dict(sorted(jobs.items(), key=lambda item: _newest_first(item[1])))

    for path, data in sorted(files.items()):
        if not (match := _ROLE_FILE.fullmatch(path)):
            continue
        role = _json(data, path)
        name = match[1]
        style = PurePosixPath(str(role.get("stylesheet") or "")).stem or None
        if style and style not in STYLES:
            notes.append(f"Template '{name}': its stylesheet {style}.css isn't bundled with cv-gen")
            style = None
        profile.roles[name] = {k: role[k] for k in ("role", "variant", "pages") if k in role}
        profile.styles[name] = style
    if not profile.roles:
        notes.append("No templates in roles/. Add one before tailoring a CV")
    check(profile)
    return Imported(profile, notes)


def from_folder(folder: Path) -> Imported:
    files = {}
    for pattern in ("main.json", "jobs/*.json", "roles/*.json"):
        for path in folder.glob(pattern):
            files[path.relative_to(folder).as_posix()] = path.read_bytes()
    return from_files(files)


def from_zip(data: bytes) -> Imported:
    if len(data) > MAX_IMPORT_BYTES:
        raise ProfileProblem("The zip file is larger than 5 MB")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            files, total = {}, 0
            for info in archive.infolist():
                name = info.filename
                if info.is_dir() or not name.endswith(".json") or ".." in name.split("/"):
                    continue
                total += info.file_size
                if total > MAX_IMPORT_BYTES:
                    raise ProfileProblem("The zip file's JSON files are larger than 5 MB")
                files[name] = archive.read(info)
    except zipfile.BadZipFile as e:
        raise ProfileProblem("That isn't a zip file") from e
    return from_files(files)


def to_zip(profile: Profile) -> bytes:
    """The profile as cv-gen's folder layout, so the cv-generator command can render it."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:

        def write(name: str, data: Any) -> None:
            archive.writestr(f"cv_source/{name}", json.dumps(data, indent=2, ensure_ascii=False))

        write("main.json", {"candidate": {**profile.contact, **profile.candidate}})
        for slug, job in profile.jobs.items():
            write(f"jobs/{slug}.json", job)
        for name, selection in profile.roles.items():
            role = {**selection, "main": "../main.json", "jobs_directory": "../jobs"}
            write(f"roles/{name}.json", role)
    return buffer.getvalue()


def _strip_top_folder(files: Mapping[str, bytes]) -> dict[str, bytes]:
    files = {name.strip("/"): data for name, data in files.items()}
    if "main.json" in files:
        return dict(files)
    tops = {name.split("/", 1)[0] for name in files if "/" in name}
    for top in tops:
        if f"{top}/main.json" in files:
            prefix = f"{top}/"
            return {n.removeprefix(prefix): d for n, d in files.items() if n.startswith(prefix)}
    return dict(files)


def _json(data: bytes, name: str) -> dict[str, Any]:
    try:
        value = json.loads(data)
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ProfileProblem(f"{name} isn't valid JSON: {e}") from e
    if not isinstance(value, dict):
        raise ProfileProblem(f"{name} must hold a JSON object")
    return value


def _newest_first(job: dict[str, Any]) -> tuple[int, int]:
    """Sorts jobs by start date, newest first, as far as "Jun 2017" style dates allow."""
    start = str((job.get("duration") or {}).get("start", "")).lower()
    year = int(match[0]) if (match := _YEAR.search(start)) else 0
    month = next((i for i, m in enumerate(_MONTHS, 1) if m in start), 0)
    return (-year, -month)


# --- What the AI is told ----------------------------------------------------------------------


def digest(profile: Profile) -> str:
    """The profile as short text for the scout. No contact details, variants or hidden jobs."""
    lines = _candidate_lines(profile.candidate)
    if jobs := profile.visible_jobs():
        lines.append("Experience, newest first:")
    for job in jobs.values():
        lines += _job_lines(job)
    lines += _education_lines(profile.candidate.get("education") or {})
    return "\n".join(lines)


def _candidate_lines(c: dict[str, Any]) -> list[str]:
    lines = [
        f"{label}: {c[key]}"
        for key, label in (
            ("headline", "Headline"),
            ("summary", "Summary"),
            ("availability", "Availability"),
        )
        if c.get(key)
    ]
    if skills := c.get("skills"):
        lines.append("Skills:")
        lines += [f"- {g.get('area')}: {', '.join(g.get('items', []))}" for g in skills]
    if highlights := c.get("highlights"):
        lines.append("Highlights:")
        lines += [f"- {h.get('subtitle')}: {h.get('text')}" for h in highlights]
    return lines


def _job_lines(job: dict[str, Any]) -> list[str]:
    duration = job.get("duration") or {}
    lines = [
        f"- {job.get('position')} at {job.get('company')}, {job.get('location')}, "
        f"{duration.get('start')} to {duration.get('end')}"
        + (f" ({job['note']})" if job.get("note") else "")
    ]
    if technologies := job.get("technologies"):
        lines.append(f"  Technologies: {', '.join(technologies)}")
    lines += [f"  - {h.get('subtitle')}: {h.get('text')}" for h in job.get("highlights", [])]
    lines += [f"  - {b.get('text')}" for b in job.get("bullet_points", [])]
    return lines


def _education_lines(education: dict[str, Any]) -> list[str]:
    lines = [
        f"Degree: {d.get('degree')}, {d.get('institution')}"
        + (f", {d['year']}" if d.get("year") else "")
        for d in education.get("degrees", [])
    ]
    lines += [f"Certification: {c.get('name')}" for c in education.get("certifications", [])]
    if languages := education.get("languages"):
        spoken = ", ".join(f"{x.get('language')} ({x.get('proficiency')})" for x in languages)
        lines.append(f"Languages: {spoken}")
    return lines


def skill_terms(profile: Profile) -> set[str]:
    """Skills and technologies, in lower case, for ranking postings without AI."""
    terms = {
        item.lower()
        for group in profile.candidate.get("skills", [])
        for item in group.get("items", [])
    }
    for job in profile.visible_jobs().values():
        terms |= {t.lower() for t in job.get("technologies", [])}
    return {t for t in terms if len(t) > 1}
