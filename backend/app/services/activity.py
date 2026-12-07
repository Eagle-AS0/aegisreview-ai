import uuid

from sqlalchemy.orm import Session

from app.models.activity_log import ActivityLog
from app.models.notification import Notification


def record_activity(
    db: Session,
    actor_id: uuid.UUID | None,
    action: str,
    resource_type: str,
    resource_id: uuid.UUID | None,
    summary: str,
) -> None:
    db.add(
        ActivityLog(
            actor_id=actor_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            summary=summary[:500],
        )
    )


def add_notification(
    db: Session,
    user_id: uuid.UUID,
    message: str,
    ticket_id: uuid.UUID | None = None,
) -> None:
    db.add(Notification(user_id=user_id, message=message[:500], ticket_id=ticket_id))
