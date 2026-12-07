"""The detailed profile: reading and editing it, importing and exporting cv-gen's files."""

from typing import Any

from cv_generator.profiles import ITEM_ID_PATTERN
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from app import cv_profile
from app.auth import CurrentUser, Db
from app.cv_profile import STYLES, Profile, ProfileProblem
from app.cv_render import render_pdf

router = APIRouter(prefix="/profile/cv")


class CvJobOut(BaseModel):
    slug: str
    hidden: bool
    content: dict[str, Any]


class Template(BaseModel):
    name: str
    style: str | None = None
    compact: bool = False
    selection: dict[str, Any]


class CvProfileOut(BaseModel):
    exists: bool
    contact: dict[str, Any]
    candidate: dict[str, Any]
    jobs: list[CvJobOut]
    templates: list[Template]
    styles: list[str]


class ContactIn(BaseModel):
    contact: dict[str, Any]


class CandidateIn(BaseModel):
    candidate: dict[str, Any]


class CvJobIn(BaseModel):
    slug: str
    hidden: bool = False
    content: dict[str, Any]


class ImportResult(BaseModel):
    saved: bool
    jobs: int
    templates: list[str]
    notes: list[str]


def _out(profile: Profile, exists: bool) -> CvProfileOut:
    return CvProfileOut(
        exists=exists,
        contact=profile.contact,
        candidate=profile.candidate,
        jobs=[
            CvJobOut(slug=slug, hidden=slug in profile.hidden, content=content)
            for slug, content in profile.jobs.items()
        ],
        templates=[
            Template(
                name=name,
                style=profile.styles.get(name),
                compact=profile.compact.get(name, False),
                selection=selection,
            )
            for name, selection in profile.roles.items()
        ],
        styles=list(STYLES),
    )


def _save(db: Db, user: CurrentUser, profile: Profile) -> CvProfileOut:
    try:
        cv_profile.save(db, user, profile)
    except ProfileProblem as e:
        db.rollback()
        raise HTTPException(422, str(e)) from e
    return _out(profile, True)


def _existing(db: Db, user: CurrentUser) -> Profile:
    if not cv_profile.exists(db, user):
        raise HTTPException(409, "Import a profile from cv-gen or add your details first")
    return cv_profile.load(db, user)


@router.get("")
def get_profile(user: CurrentUser, db: Db) -> CvProfileOut:
    return _out(cv_profile.load(db, user), cv_profile.exists(db, user))


@router.put("/contact")
def update_contact(body: ContactIn, user: CurrentUser, db: Db) -> CvProfileOut:
    profile = cv_profile.load(db, user)
    profile.contact = body.contact
    return _save(db, user, profile)


@router.put("/candidate")
def update_candidate(body: CandidateIn, user: CurrentUser, db: Db) -> CvProfileOut:
    profile = cv_profile.load(db, user)
    profile.candidate = {
        k: v for k, v in body.candidate.items() if k not in cv_profile.CONTACT_FIELDS
    }
    return _save(db, user, profile)


@router.put("/jobs/{slug}")
def save_job(slug: str, body: CvJobIn, user: CurrentUser, db: Db) -> CvProfileOut:
    """Adds a job, or changes one. A new slug renames it, which templates must not be using."""
    profile = _existing(db, user)
    if body.slug != slug and body.slug in profile.jobs:
        raise HTTPException(409, f"There is already a job with the ID {body.slug!r}")
    # Rebuilt in order, so a renamed job keeps its place.
    profile.jobs = {
        (body.slug if s == slug else s): (body.content if s == slug else c)
        for s, c in profile.jobs.items()
    }
    profile.jobs.setdefault(body.slug, body.content)
    profile.hidden.discard(slug)
    if body.hidden:
        profile.hidden.add(body.slug)
    return _save(db, user, profile)


@router.delete("/jobs/{slug}")
def delete_job(slug: str, user: CurrentUser, db: Db) -> CvProfileOut:
    profile = _existing(db, user)
    if profile.jobs.pop(slug, None) is None:
        raise HTTPException(404, "Not found")
    profile.hidden.discard(slug)
    return _save(db, user, profile)


@router.put("/job-order")
def order_jobs(slugs: list[str], user: CurrentUser, db: Db) -> CvProfileOut:
    profile = _existing(db, user)
    if sorted(slugs) != sorted(profile.jobs):
        raise HTTPException(422, "List every job once")
    profile.jobs = {slug: profile.jobs[slug] for slug in slugs}
    return _save(db, user, profile)


@router.put("/templates/{name}")
def save_template(name: str, body: Template, user: CurrentUser, db: Db) -> CvProfileOut:
    profile = _existing(db, user)
    if body.name != name and body.name in profile.roles:
        raise HTTPException(409, f"There is already a template named {body.name!r}")
    if not ITEM_ID_PATTERN.fullmatch(body.name):
        raise HTTPException(422, "Use lowercase letters, digits, '.', '_' and '-' in the name")
    for old in {name, body.name}:
        profile.roles.pop(old, None)
    profile.roles[body.name] = body.selection
    profile.styles[body.name] = body.style
    profile.compact[body.name] = body.compact
    return _save(db, user, profile)


@router.delete("/templates/{name}")
def delete_template(name: str, user: CurrentUser, db: Db) -> CvProfileOut:
    profile = _existing(db, user)
    if profile.roles.pop(name, None) is None:
        raise HTTPException(404, "Not found")
    return _save(db, user, profile)


@router.get("/templates/{name}/pdf")
def template_pdf(name: str, user: CurrentUser, db: Db) -> Response:
    profile = _existing(db, user)
    if name not in profile.roles:
        raise HTTPException(404, "Not found")
    try:
        pdf, _ = render_pdf(
            profile, profile.roles[name], profile.styles.get(name), profile.compact.get(name, False)
        )
    except ProfileProblem as e:
        raise HTTPException(422, str(e)) from e
    return Response(
        pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="cv-{name}.pdf"'},
    )


@router.post("/import")
async def import_zip(
    request: Request, user: CurrentUser, db: Db, dry_run: bool = False
) -> ImportResult:
    """Replaces the profile with a zip of cv-gen's folder. The upload is the request body."""
    data = await request.body()
    try:
        imported = cv_profile.from_zip(data)
        if not dry_run:
            cv_profile.save(db, user, imported.profile)
    except ProfileProblem as e:
        db.rollback()
        raise HTTPException(422, str(e)) from e
    return ImportResult(
        saved=not dry_run,
        jobs=len(imported.profile.jobs),
        templates=list(imported.profile.roles),
        notes=imported.notes,
    )


@router.get("/export")
def export_zip(user: CurrentUser, db: Db) -> Response:
    profile = _existing(db, user)
    return Response(
        cv_profile.to_zip(profile),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="cv-profile.zip"'},
    )
