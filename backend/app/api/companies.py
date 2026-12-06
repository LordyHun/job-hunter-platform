from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.auth import CurrentUser, Db, get_owned
from app.identity import company_key
from app.models import Company
from app.sources.career_boards import board_from_url

router = APIRouter(prefix="/companies")


class CompanyIn(BaseModel):
    name: str
    board_url: str | None = None
    excluded: bool = False
    excluded_reason: str | None = None


class CompanyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    board_kind: str | None
    board_slug: str | None
    excluded: bool
    excluded_reason: str | None


@router.get("")
def list_companies(user: CurrentUser, db: Db) -> list[CompanyOut]:
    rows = db.scalars(select(Company).where(Company.user_id == user.id).order_by(Company.name))
    return [CompanyOut.model_validate(c) for c in rows]


@router.post("")
def save_company(body: CompanyIn, user: CurrentUser, db: Db) -> CompanyOut:
    """Adds a company, or updates the one with the same name."""
    board = board_from_url(body.board_url)
    if body.board_url and not board:
        raise HTTPException(
            422, "Use an Ashby, Greenhouse, Lever, Personio, Teamtailor or Workable careers link"
        )
    if not board and not body.excluded:
        raise HTTPException(422, "Add a careers link to watch, or exclude the company")

    key = company_key(body.name)
    company = db.scalar(select(Company).where(Company.user_id == user.id, Company.name_key == key))
    if not company:
        company = Company(user_id=user.id, name=body.name, name_key=key)
        db.add(company)
    if board:
        company.board_kind, company.board_slug = board
    company.excluded = body.excluded
    company.excluded_reason = body.excluded_reason if body.excluded else None
    db.commit()
    return CompanyOut.model_validate(company)


@router.delete("/{id}", status_code=204)
def delete_company(id: int, user: CurrentUser, db: Db) -> None:
    db.delete(get_owned(db, Company, id, user))
    db.commit()
