from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select

from app.auth import CurrentUser, Db, password_hash
from app.models import Schedule, User
from app.scout.schedule import next_run

router = APIRouter()


def _blank_is_none(value: object) -> object:
    return None if isinstance(value, str) and not value.strip() else value


class Login(BaseModel):
    username: str
    password: str


class Account(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    username: str
    timezone: str
    preferences: str
    pay_minimum: int | None
    pay_target: int | None


class AccountUpdate(BaseModel):
    timezone: str
    preferences: str
    # Gross euros per year. A form sends an empty field as "".
    pay_minimum: Annotated[Annotated[int, Field(ge=0)] | None, BeforeValidator(_blank_is_none)] = (
        None
    )
    pay_target: Annotated[Annotated[int, Field(ge=0)] | None, BeforeValidator(_blank_is_none)] = (
        None
    )

    @model_validator(mode="after")
    def target_not_below_minimum(self) -> AccountUpdate:
        if self.pay_minimum and self.pay_target and self.pay_target < self.pay_minimum:
            raise ValueError("The target pay can't be below the minimum")
        return self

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
    user.preferences = body.preferences
    user.pay_minimum, user.pay_target = body.pay_minimum, body.pay_target
    if user.timezone != body.timezone:
        user.timezone = body.timezone
        for schedule in db.scalars(select(Schedule).where(Schedule.user_id == user.id)):
            schedule.next_run_at = next_run(schedule.cron, user.timezone)
    db.commit()
    return Account.model_validate(user)
