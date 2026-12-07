import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.ticket import TicketStatus


class TicketCreate(BaseModel):
    title: str = Field(min_length=3, max_length=255)
    description: str = Field(min_length=10, max_length=10_000)


class TicketUpdate(BaseModel):
    status: TicketStatus


class TicketAssign(BaseModel):
    assigned_to_id: uuid.UUID | None


class TicketRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_by_id: uuid.UUID
    created_by_name: str
    created_by_email: str
    title: str
    description: str
    status: TicketStatus
    assigned_to_id: uuid.UUID | None
    assigned_to_name: str | None
    created_at: datetime
    updated_at: datetime


class TicketMessageCreate(BaseModel):
    body: str = Field(min_length=1, max_length=10_000)


class TicketMessageRead(BaseModel):
    id: uuid.UUID
    ticket_id: uuid.UUID
    sender_id: uuid.UUID
    sender_name: str
    body: str
    created_at: datetime
