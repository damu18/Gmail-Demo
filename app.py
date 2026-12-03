import os, smtplib
from email.message import EmailMessage
from pathlib import Path
import anyio
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, EmailStr
from supabase import create_client
from fuzzy_classifier import classify_email_fuzzy

from ticket_service import (
    TicketAssign,
    TicketCreate,
    TicketStatusUpdate,
    build_assignment_update,
    build_status_update,
)
from supabase_tickets import create_ticket_and_acknowledge

load_dotenv(Path(__file__).resolve().parent / ".env")
from email_processor import analyze_and_store_email_async
from email_read import read_email_by_id
from email_processor import fetch_and_process_unseen_emails

supabase = create_client(os.environ["SUPABASE_URL"].strip(), os.environ["SUPABASE_KEY"].strip())
ALLOWED_RECIPIENTS = {
    e.strip().lower()
    for e in [
        os.environ.get("GMAIL_USER"),
        "damu113518@gmail.com",
        "damusrinu123456@gmail.com",
    ]
    if e and e.strip()
}
app = FastAPI(title="SMTP & IMAP Email Automation API")


class EmailPayload(BaseModel):
    recipient: str = "damusrinu123456@gmail.com"
    subject: str
    body: str


class IncomingEmailPayload(BaseModel):
    sender_name: str | None = None
    sender_email: EmailStr
    subject: str | None = None
    body: str | None = None


def send_smtp(to: str, subject: str, body: str):
    if to.strip().lower() not in ALLOWED_RECIPIENTS:
        raise PermissionError(f"Safety block: '{to}' is not allowed.")

    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = os.environ["GMAIL_USER"], to.strip(), subject
    msg.set_content(body)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
        s.login(msg["From"], os.environ["GMAIL_APP_PASSWORD"].replace(" ", ""))
        s.send_message(msg)
    return {"to": msg["To"], "subject": subject, "status": "sent"}


async def _send_assignment_email(ticket: dict):
    subject = f"[{ticket['ticket_code']}] Ticket Assigned - {ticket.get('department', '')}"
    body = (
        f"Hello,\n\n"
        f"Ticket {ticket['ticket_code']} has been assigned to you by {ticket.get('assigned_by') or 'Manager'}.\n"
        f"Department: {ticket.get('department')}\n"
        f"Priority: {ticket.get('priority')}\n"
        f"SLA Duration: {ticket.get('sla_duration')}\n"
        f"Due At (UTC): {ticket.get('due_at')}\n"
        f"Subject: {ticket.get('subject')}\n"
    )
    await anyio.to_thread.run_sync(send_smtp, ticket["assigned_to"], subject, body)


async def _send_resolution_email(ticket: dict):
    resolved_by = ticket.get("updated_by") or ticket.get("assigned_to") or "Support Team"
    subject = f"[{ticket['ticket_code']}] Ticket Resolved"
    body = (
        f"Hello {ticket.get('sender_name') or 'there'},\n\n"
        f"Your ticket {ticket['ticket_code']} ({ticket.get('subject') or 'your issue'}) "
        f"has been marked as Resolved by {resolved_by}.\n\n"
        f"Please confirm if your issue is resolved, or reach out / raise a new ticket if the issue continues.\n"
    )
    await anyio.to_thread.run_sync(send_smtp, ticket["sender_email"], subject, body)


@app.get("/greet")
def greet():
    return "Welcome to SMTP & IMAP."


@app.post("/send-email")
async def send_email_route(p: EmailPayload):
    try:
        return {"status": "success", "data": await anyio.to_thread.run_sync(send_smtp, p.recipient, p.subject, p.body)}
    except PermissionError as e:
        raise HTTPException(403, str(e))
    except Exception as e:
        raise HTTPException(500, str(e))


@app.get("/emails")
async def get_emails(folder: str = None):
    try:
        q = supabase.table("emails").select("*")
        res = await anyio.to_thread.run_sync(lambda: (q.ilike("folder", folder.strip()) if folder else q).execute())
        return {"status": "success", "folder": folder or "all", "data": res.data}
    except Exception as e:
        raise HTTPException(500, str(e))


@app.post("/process-email/{email_id}")
async def process_email(email_id: int, folder: str = "INBOX"):
    try:
        data = await anyio.to_thread.run_sync(read_email_by_id, email_id, folder)
        if not f"{data.get('subject', '')} {data.get('body', '')}".strip():
            raise HTTPException(400, f"Email ID {email_id} has no readable text")

        await analyze_and_store_email_async(data)
        return {"status": "success", "id": email_id, "folder": folder, "message": "Email processed successfully"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, str(e))


@app.post("/api/read-unseen-emails")
async def read_unseen_emails(limit: int = 25):
    await fetch_and_process_unseen_emails(limit=limit)
    return {"message": "Successfully read and processed UNSEEN emails"}


@app.post("/tickets/from-email")
async def create_ticket_endpoint(payload: TicketCreate):
    try:
        return await anyio.to_thread.run_sync(
            create_ticket_and_acknowledge, payload
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/tickets/classify-and-create")
async def classify_and_create_ticket(payload: IncomingEmailPayload):
    try:
        department, priority = await anyio.to_thread.run_sync(
            classify_email_fuzzy, payload.subject, payload.body
        )
        ticket_payload = TicketCreate(
            sender_name=payload.sender_name,
            sender_email=payload.sender_email,
            subject=payload.subject,
            body=payload.body,
            department=department,
            priority=priority,
        )
        return await anyio.to_thread.run_sync(
            create_ticket_and_acknowledge, ticket_payload
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.patch("/tickets/{ticket_code}/assign")
async def assign_ticket(ticket_code: str, payload: TicketAssign):
    try:
        existing = await anyio.to_thread.run_sync(
            lambda: supabase.table("tickets").select("*").eq("ticket_code", ticket_code).execute()
        )
        if not existing.data:
            raise HTTPException(status_code=404, detail=f"Ticket {ticket_code} not found")

        update_data = build_assignment_update(payload)
        updated = await anyio.to_thread.run_sync(
            lambda: supabase.table("tickets").update(update_data).eq("ticket_code", ticket_code).execute()
        )
        if not updated.data:
            raise HTTPException(status_code=500, detail="Failed to assign ticket")

        ticket = updated.data[0]
        await _send_assignment_email(ticket)
        return {"status": "success", "ticket": ticket}
    except HTTPException:
        raise
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.patch("/tickets/{ticket_code}/status")
async def update_ticket_status(ticket_code: str, payload: TicketStatusUpdate):
    try:
        existing = await anyio.to_thread.run_sync(
            lambda: supabase.table("tickets").select("*").eq("ticket_code", ticket_code).execute()
        )
        if not existing.data:
            raise HTTPException(status_code=404, detail=f"Ticket {ticket_code} not found")

        update_data = build_status_update(payload)
        updated = await anyio.to_thread.run_sync(
            lambda: supabase.table("tickets").update(update_data).eq("ticket_code", ticket_code).execute()
        )
        if not updated.data:
            raise HTTPException(status_code=500, detail="Failed to update ticket status")

        ticket = updated.data[0]
        ticket["updated_by"] = payload.updated_by

        if payload.status == "Resolved":
            try:
                await _send_resolution_email(ticket)
            except PermissionError:
                pass

        return {"status": "success", "ticket": ticket}
    except HTTPException:
        raise
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/tickets")
async def list_tickets(
    department: str | None = None,
    status: str | None = None,
    assigned_to: str | None = None,
):
    try:
        def _query():
            q = supabase.table("tickets").select("*").order("id", desc=False)
            if department and department.strip().lower() != "all":
                q = q.eq("department", department.strip())
            if status and status.strip().lower() != "all":
                q = q.eq("status", status.strip())
            if assigned_to and assigned_to.strip().lower() != "all":
                q = q.eq("assigned_to", assigned_to.strip())
            return q.execute()

        res = await anyio.to_thread.run_sync(_query)
        return {"status": "success", "count": len(res.data), "tickets": res.data}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))