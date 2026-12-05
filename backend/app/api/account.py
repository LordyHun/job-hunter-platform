from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy import select

from app.auth import CurrentUser, Db, password_hash
from app.models import Schedule, User
from app.scout.schedule import next_run

router = APIRouter()


class Login(BaseModel):
    username: str
    password: str


class Account(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    username: str
    timezone: str
    profile: str


class AccountUpdate(BaseModel):
    timezone: str
    profile: str

    @field_validator("timezone")
    @classmethod
    def known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as e:
            raise ValueError("Unknown timezone. Use a name like Europe/Athens") from e
        return value


@router.post("/login")
def login(body: Login, request: Request, db: Db) -> Account:
    user = db.scalar(select(User).where(User.username == body.username))
    if not user or not password_hash.verify(body.password, user.password_hash):
        raise HTTPException(401, "Wrong username or password")
    request.session["user_id"] = user.id
    return Account.model_validate(user)


@router.post("/logout", status_code=204)
def logout(request: Request) -> None:
    request.session.clear()


@router.get("/account")
def get_account(user: CurrentUser) -> Account:
    return Account.model_validate(user)


@router.put("/account")
def update_account(body: AccountUpdate, user: CurrentUser, db: Db) -> Account:
    user.profile = body.profile
    if user.timezone != body.timezone:
        user.timezone = body.timezone
        for schedule in db.scalars(select(Schedule).where(Schedule.user_id == user.id)):
            schedule.next_run_at = next_run(schedule.cron, user.timezone)
    db.commit()
    return Account.model_validate(user)
