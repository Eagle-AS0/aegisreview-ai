import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.db.session import get_db
from app.models.ticket import Ticket, TicketStatus
from app.models.user import User, UserRole
from app.models.ticket_message import TicketMessage
from app.schemas.ticket import (
    TicketAssign,
    TicketCreate,
    TicketMessageCreate,
    TicketMessageRead,
    TicketRead,
    TicketUpdate,
)
from app.services.activity import add_notification, record_activity

router = APIRouter(prefix="/tickets", tags=["tickets"])


def _ticket_for_user(db: Session, ticket_id: uuid.UUID, current_user: User) -> Ticket:
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found")
    if current_user.role == UserRole.ADMIN:
        return ticket
    if current_user.role == UserRole.DEVELOPER and ticket.assigned_to_id == current_user.id:
        return ticket
    if ticket.created_by_id == current_user.id:
        return ticket
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found")


def _notify_ticket_participants(db: Session, ticket: Ticket, sender_id: uuid.UUID, message: str) -> None:
    recipients = {ticket.created_by_id, ticket.assigned_to_id}
    for recipient_id in recipients:
        if recipient_id is not None and recipient_id != sender_id:
            add_notification(db, recipient_id, message, ticket.id)


@router.post("", response_model=TicketRead, status_code=status.HTTP_201_CREATED)
def create_ticket(
    payload: TicketCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Ticket:
    ticket = Ticket(created_by_id=current_user.id, **payload.model_dump())
    db.add(ticket)
    db.flush()
    record_activity(
        db,
        current_user.id,
        "ticket.created",
        "ticket",
        ticket.id,
        f"Created support ticket: {ticket.title}",
    )
    admins = db.query(User).filter(User.role == UserRole.ADMIN, User.is_active.is_(True)).all()
    for admin in admins:
        add_notification(db, admin.id, f"New support ticket: {ticket.title}", ticket.id)
    db.commit()
    db.refresh(ticket)
    return ticket


@router.get("", response_model=list[TicketRead])
def list_tickets(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[Ticket]:
    query = db.query(Ticket)
    if current_user.role == UserRole.DEVELOPER:
        query = query.filter(
            or_(Ticket.assigned_to_id == current_user.id, Ticket.created_by_id == current_user.id)
        )
    elif current_user.role != UserRole.ADMIN:
        query = query.filter(Ticket.created_by_id == current_user.id)
    return query.order_by(Ticket.created_at.desc()).all()


@router.patch("/{ticket_id}", response_model=TicketRead)
def update_ticket(
    ticket_id: uuid.UUID,
    payload: TicketUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Ticket:
    if current_user.role not in {UserRole.ADMIN, UserRole.DEVELOPER}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Support staff privileges required")
    ticket = _ticket_for_user(db, ticket_id, current_user)
    if ticket.status != payload.status:
        previous_status = ticket.status.value
        ticket.status = payload.status
        _notify_ticket_participants(
            db,
            ticket,
            current_user.id,
            f"Ticket status changed from {previous_status} to {payload.status.value}.",
        )
        record_activity(
            db,
            current_user.id,
            "ticket.status_changed",
            "ticket",
            ticket.id,
            f"Changed ticket status to {payload.status.value}: {ticket.title}",
        )
    db.commit()
    db.refresh(ticket)
    return ticket


@router.post("/{ticket_id}/assign", response_model=TicketRead)
def assign_ticket(
    ticket_id: uuid.UUID,
    payload: TicketAssign,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_admin),
) -> Ticket:
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found")
    developer = db.get(User, payload.assigned_to_id) if payload.assigned_to_id else None
    if payload.assigned_to_id and (
        developer is None or developer.role != UserRole.DEVELOPER or not developer.is_active
    ):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Assignee must be an active developer")

    previous_assignee = ticket.assigned_to_id
    ticket.assigned_to_id = payload.assigned_to_id
    if previous_assignee != ticket.assigned_to_id:
        if developer is not None:
            add_notification(db, developer.id, f"Ticket assigned to you: {ticket.title}", ticket.id)
        add_notification(db, ticket.created_by_id, "Support ticket assignment changed.", ticket.id)
        assignee_name = developer.full_name if developer is not None else "the unassigned queue"
        record_activity(
            db,
            current_admin.id,
            "ticket.assigned",
            "ticket",
            ticket.id,
            f"Assigned ticket to {assignee_name}: {ticket.title}",
        )
    db.commit()
    db.refresh(ticket)
    return ticket


@router.get("/{ticket_id}", response_model=TicketRead)
def get_ticket(
    ticket_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Ticket:
    return _ticket_for_user(db, ticket_id, current_user)


@router.get("/{ticket_id}/messages", response_model=list[TicketMessageRead])
def list_ticket_messages(
    ticket_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[TicketMessageRead]:
    ticket = _ticket_for_user(db, ticket_id, current_user)
    rows = (
        db.query(TicketMessage, User.full_name)
        .join(User, TicketMessage.sender_id == User.id)
        .filter(TicketMessage.ticket_id == ticket.id)
        .order_by(TicketMessage.created_at.asc())
        .all()
    )
    return [
        TicketMessageRead(
            id=message.id,
            ticket_id=message.ticket_id,
            sender_id=message.sender_id,
            sender_name=sender_name,
            body=message.body,
            created_at=message.created_at,
        )
        for message, sender_name in rows
    ]


@router.post("/{ticket_id}/messages", response_model=TicketMessageRead, status_code=status.HTTP_201_CREATED)
def create_ticket_message(
    ticket_id: uuid.UUID,
    payload: TicketMessageCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> TicketMessageRead:
    ticket = _ticket_for_user(db, ticket_id, current_user)
    body = payload.body.strip()
    if not body:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Message cannot be blank")
    if ticket.status == TicketStatus.CLOSED:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Closed tickets cannot receive messages")

    message = TicketMessage(ticket_id=ticket.id, sender_id=current_user.id, body=body)
    db.add(message)
    ticket.updated_at = datetime.now(timezone.utc)
    _notify_ticket_participants(db, ticket, current_user.id, f"New message on support ticket: {ticket.title}")
    if ticket.assigned_to_id is None and current_user.role == UserRole.USER:
        admins = db.query(User).filter(User.role == UserRole.ADMIN, User.is_active.is_(True)).all()
        for admin in admins:
            add_notification(db, admin.id, f"New message on support ticket: {ticket.title}", ticket.id)
    record_activity(
        db,
        current_user.id,
        "ticket.message_created",
        "ticket",
        ticket.id,
        f"Added a message to support ticket: {ticket.title}",
    )
    db.commit()
    db.refresh(message)
    return TicketMessageRead(
        id=message.id,
        ticket_id=message.ticket_id,
        sender_id=message.sender_id,
        sender_name=current_user.full_name,
        body=message.body,
        created_at=message.created_at,
    )
