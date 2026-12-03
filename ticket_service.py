from datetime import datetime, timedelta, timezone
from typing import Literal
from pydantic import BaseModel, EmailStr

SLA_MAP: dict[str, tuple[str, timedelta]] = {
    "High": ("1 day", timedelta(days=1)),
    "Medium": ("2 days", timedelta(days=2)),
    "Low": ("3 days", timedelta(days=3)),
}

TicketStatus = Literal["Open", "In Progress", "Resolved"]


class TicketCreate(BaseModel):
    sender_name: str | None = None
    sender_email: EmailStr
    subject: str | None = None
    body: str | None = None
    department: str
    priority: str


class TicketAssign(BaseModel):
    assigned_to: str
    assigned_by: str


class TicketStatusUpdate(BaseModel):
    status: TicketStatus
    updated_by: str


def format_ticket_code(seq_number: int) -> str:
    return f"TICKET-{seq_number:03d}"


def build_ticket_record(payload: TicketCreate, seq_number: int) -> dict:
    priority_clean = payload.priority.capitalize()
    sla_label, delta = SLA_MAP.get(priority_clean, ("3 days", timedelta(days=3)))
    now = datetime.now(timezone.utc)

    return {
        "ticket_code": format_ticket_code(seq_number),
        "sender_name": payload.sender_name,
        "sender_email": str(payload.sender_email),
        "subject": payload.subject,
        "body": payload.body,
        "department": payload.department,
        "priority": priority_clean,
        "sla_duration": sla_label,
        "due_at": (now + delta).isoformat(),
        "status": "Open",
    }


def build_assignment_update(payload: TicketAssign) -> dict:
    assigned_at = datetime.now(timezone.utc).isoformat()
    return {
        "assigned_to": payload.assigned_to,
        "assigned_by": payload.assigned_by,
        "assigned_at": assigned_at,
        "status": "In Progress",
    }


def build_status_update(payload: TicketStatusUpdate) -> dict:
    update_data: dict = {
        "status": payload.status,
    }
    if payload.status == "Resolved":
        update_data["resolved_at"] = datetime.now(timezone.utc).isoformat()
    return update_data