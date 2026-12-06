from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy import select

from app.auth import CurrentUser, Db, get_owned
from app.models import Prompt
from app.sources.remote import countries

router = APIRouter(prefix="/prompts")


class PromptIn(BaseModel):
    name: str
    body: str
    feed_keywords: str = ""
    remote_from: str = ""

    @field_validator("remote_from")
    @classmethod
    def known_countries(cls, value: str) -> str:
        return ", ".join(countries(value))  # its ValueError becomes a 422 that names them


class PromptOut(PromptIn):
    model_config = ConfigDict(from_attributes=True)

    id: int


@router.get("")
def list_prompts(user: CurrentUser, db: Db) -> list[PromptOut]:
    prompts = db.scalars(select(Prompt).where(Prompt.user_id == user.id).order_by(Prompt.name))
    return [PromptOut.model_validate(p) for p in prompts]


@router.post("", status_code=201)
def create_prompt(body: PromptIn, user: CurrentUser, db: Db) -> PromptOut:
    prompt = Prompt(user_id=user.id, **body.model_dump())
    db.add(prompt)
    db.commit()
    return PromptOut.model_validate(prompt)


@router.put("/{id}")
def update_prompt(id: int, body: PromptIn, user: CurrentUser, db: Db) -> PromptOut:
    prompt = get_owned(db, Prompt, id, user)
    for field, value in body.model_dump().items():
        setattr(prompt, field, value)
    db.commit()
    return PromptOut.model_validate(prompt)


@router.delete("/{id}", status_code=204)
def delete_prompt(id: int, user: CurrentUser, db: Db) -> None:
    """Also deletes the prompt's schedules. Past runs are kept."""
    db.delete(get_owned(db, Prompt, id, user))
    db.commit()
