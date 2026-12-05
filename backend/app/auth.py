from collections.abc import Iterator
from typing import Annotated, Protocol

from fastapi import Depends, HTTPException, Request
from pwdlib import PasswordHash
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.models import User

password_hash = PasswordHash.recommended()


def get_db() -> Iterator[Session]:
    with SessionLocal() as db:
        yield db


Db = Annotated[Session, Depends(get_db)]


def get_current_user(request: Request, db: Db) -> User:
    user = db.get(User, request.session.get("user_id", 0))
    if not user:
        raise HTTPException(401, "Please log in")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


class Owned(Protocol):
    user_id: int


def get_owned[T: Owned](db: Session, model: type[T], id: int, user: User) -> T:
    """Load a row, or 404 if it doesn't exist or belongs to someone else."""
    row = db.get(model, id)
    if row is None or row.user_id != user.id:
        raise HTTPException(404, "Not found")
    return row
