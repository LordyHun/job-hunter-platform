"""CVs tailored to a job: asking an AI to pick, changing its picks, and making the PDF."""

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app import cv_profile
from app.auth import CurrentUser, Db, get_owned
from app.cv_profile import ProfileProblem
from app.cv_render import render_pdf
from app.jobs import add_event
from app.models import Job, Run, TailoredCv, now
from app.scout.schedule import TAILOR

router = APIRouter(prefix="/jobs/{job_id}/cvs")


class TailoredCvOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    job_id: int
    run_id: int | None
    template: str
    style: str | None
    compact: bool
    selection: dict[str, Any]
    ai_note: str | None
    warnings: list[str]
    pdf_made_at: datetime | None
    created_at: datetime
    status: str = "ready"  # the run's: queued, running, failed or succeeded


class NewTailoredCv(BaseModel):
    template: str
    provider: Literal["claude", "codex"]
    model: str | None = None
    # When the job has no saved posting text and its page can't be read.
    posting_text: str | None = None


class SelectionUpdate(BaseModel):
    selection: dict[str, Any]
    style: str | None
    compact: bool


def _out(db: Db, cv: TailoredCv) -> TailoredCvOut:
    run = db.get(Run, cv.run_id) if cv.run_id else None
    return TailoredCvOut.model_validate(cv).model_copy(
        update={"status": run.status if run else "succeeded"}
    )


def _owned_cv(db: Db, user: CurrentUser, job_id: int, id: int) -> TailoredCv:
    cv = get_owned(db, TailoredCv, id, user)
    if cv.job_id != job_id:
        raise HTTPException(404, "Not found")
    return cv


@router.get("")
def list_cvs(job_id: int, user: CurrentUser, db: Db) -> list[TailoredCvOut]:
    job = get_owned(db, Job, job_id, user)
    cvs = db.scalars(
        select(TailoredCv).where(TailoredCv.job_id == job.id).order_by(TailoredCv.id.desc())
    )
    return [_out(db, cv) for cv in cvs]


@router.post("", status_code=201)
def tailor_cv(job_id: int, body: NewTailoredCv, user: CurrentUser, db: Db) -> TailoredCvOut:
    """Queues a run in which the AI picks the items. The worker does the rest."""
    job = get_owned(db, Job, job_id, user)
    if not cv_profile.exists(db, user):
        raise HTTPException(409, "Add your detailed profile on the Profile page first")
    profile = cv_profile.load(db, user)
    if body.template not in profile.roles:
        raise HTTPException(422, f"No CV template named {body.template!r}")
    pasted = (body.posting_text or "").strip()
    run = Run(user_id=user.id, provider=body.provider, model=body.model or None, trigger=TAILOR)
    db.add(run)
    db.flush()
    cv = TailoredCv(
        user_id=user.id,
        job_id=job.id,
        run_id=run.id,
        template=body.template,
        style=profile.styles.get(body.template),
        compact=profile.compact.get(body.template, False),
        posting_text=pasted or None,
        warnings=[],
    )
    db.add(cv)
    db.commit()
    return _out(db, cv)


@router.get("/{id}")
def get_cv(job_id: int, id: int, user: CurrentUser, db: Db) -> TailoredCvOut:
    return _out(db, _owned_cv(db, user, job_id, id))


@router.put("/{id}")
def update_cv(
    job_id: int, id: int, body: SelectionUpdate, user: CurrentUser, db: Db
) -> TailoredCvOut:
    """Your changes to the picks. They are checked like a template, and the old PDF is dropped."""
    cv = _owned_cv(db, user, job_id, id)
    if body.style not in (None, *cv_profile.STYLES):
        raise HTTPException(422, "Unknown style")
    try:
        cv_profile.resolve(cv_profile.load(db, user), body.selection, with_contact=False)
    except ProfileProblem as e:
        raise HTTPException(422, str(e)) from e
    cv.selection, cv.style, cv.compact = body.selection, body.style, body.compact
    cv.pdf, cv.pdf_made_at = None, None
    db.commit()
    return _out(db, cv)


@router.post("/{id}/pdf")
def make_pdf(job_id: int, id: int, user: CurrentUser, db: Db) -> TailoredCvOut:
    cv = _owned_cv(db, user, job_id, id)
    if not cv.selection:
        raise HTTPException(409, "Nothing has been picked yet")
    try:
        pdf, layout = render_pdf(cv_profile.load(db, user), cv.selection, cv.style, cv.compact)
    except ProfileProblem as e:
        raise HTTPException(422, str(e)) from e
    cv.pdf, cv.pdf_made_at = pdf, now()
    cv.warnings = [w for w in cv.warnings if not w.startswith("Layout: ")] + [
        f"Layout: {w}" for w in layout
    ]
    # One timeline entry per CV, however often its PDF is made again.
    job, note = db.get_one(Job, job_id), f"CV {cv.id}, from the {cv.template} template"
    if not any(e.type == "cv_made" and e.note == note for e in job.events):
        add_event(job, "cv_made", "you", note=note)
    db.commit()
    return _out(db, cv)


@router.get("/{id}/pdf")
def download_pdf(job_id: int, id: int, user: CurrentUser, db: Db) -> Response:
    cv = _owned_cv(db, user, job_id, id)
    if cv.pdf is None:
        raise HTTPException(404, "Make the PDF first")
    job = db.get_one(Job, job_id)
    name = "".join(c if c.isalnum() else "-" for c in f"cv {job.company} {job.title}".lower())
    return Response(
        cv.pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{name[:80]}.pdf"'},
    )


@router.delete("/{id}", status_code=204)
def delete_cv(job_id: int, id: int, user: CurrentUser, db: Db) -> None:
    cv = _owned_cv(db, user, job_id, id)
    run = db.get(Run, cv.run_id) if cv.run_id else None
    if run and run.status == "queued":
        db.delete(run)
    db.delete(cv)
    db.commit()
