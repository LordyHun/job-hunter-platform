from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select, update

from app.auth import CurrentUser, Db, get_owned
from app.models import Notification, now

router = APIRouter()


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: str
    title: str
    body: str
    run_id: int | None
    job_id: int | None
    created_at: datetime
    read_at: datetime | None


class NotificationList(BaseModel):
    unread: int
    items: list[NotificationOut]


@router.get("/notifications")
def list_notifications(user: CurrentUser, db: Db) -> NotificationList:
    """The latest 100, newest first, and how many of all of them are unread."""
    mine = Notification.user_id == user.id
    unread = db.scalar(select(func.count()).where(mine, Notification.read_at.is_(None))) or 0
    items = db.scalars(select(Notification).where(mine).order_by(Notification.id.desc()).limit(100))
    return NotificationList(unread=unread, items=[NotificationOut.model_validate(n) for n in items])


@router.post("/notifications/{id}/read")
def mark_read(id: int, user: CurrentUser, db: Db) -> NotificationOut:
    notification = get_owned(db, Notification, id, user)
    notification.read_at = notification.read_at or now()
    db.commit()
    return NotificationOut.model_validate(notification)


@router.post("/notifications/read-all", status_code=204)
def mark_all_read(user: CurrentUser, db: Db) -> None:
    db.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.read_at.is_(None))
        .values(read_at=now())
    )
    db.commit()
