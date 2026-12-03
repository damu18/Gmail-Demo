import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from dotenv import load_dotenv
import anyio

load_dotenv()

SMTP_SERVER = "smtp.gmail.com"
SMTP_PORT = 587
GMAIL_USER = os.getenv("GMAIL_USER")
GMAIL_APP_PASSWORD = (os.getenv("GMAIL_APP_PASSWORD") or "").replace(" ", "")

ALLOWED_TEST_RECIPIENTS = {
    email.strip().lower()
    for email in [
        GMAIL_USER,
        "damu113518@gmail.com",
        "damusrinu123456@gmail.com",
    ]
    if email and email.strip()
}


def send_email(recipient: str, subject: str, body: str) -> dict[str, str]:
    clean_recipient = recipient.strip().lower()
    if clean_recipient not in ALLOWED_TEST_RECIPIENTS:
        return {"to": recipient.strip(), "subject": subject, "status": "skipped"}

    msg = MIMEMultipart()
    msg["From"] = GMAIL_USER
    msg["To"] = recipient.strip()
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain"))

    with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
        server.starttls()
        server.login(GMAIL_USER, GMAIL_APP_PASSWORD)
        server.sendmail(GMAIL_USER, recipient.strip(), msg.as_string())

    return {"to": recipient.strip(), "subject": subject, "status": "sent"}


async def send_assignment_email(ticket: dict) -> dict[str, str]:
    subject = f"[{ticket['ticket_code']}] New Ticket Assigned - {ticket.get('department', '')}"
    body = (
        f"Hello,\n\n"
        f"Ticket {ticket['ticket_code']} has been assigned to you by {ticket.get('assigned_by') or 'Manager'}.\n"
        f"Department: {ticket.get('department')}\n"
        f"Priority: {ticket.get('priority')}\n"
        f"SLA Duration: {ticket.get('sla_duration')}\n"
        f"Due At (UTC): {ticket.get('due_at')}\n"
        f"Subject: {ticket.get('subject')}\n"
        f"Description: {ticket.get('body') or ''}\n"
    )
    return await anyio.to_thread.run_sync(
        send_email, ticket["assigned_to"], subject, body
    )


async def send_resolution_email(ticket: dict) -> dict[str, str]:
    resolved_by = ticket.get("updated_by") or ticket.get("assigned_to") or "Support Team"
    subject = f"[{ticket['ticket_code']}] Ticket Resolved"
    body = (
        f"Hello {ticket.get('sender_name') or 'there'},\n\n"
        f"Your ticket {ticket['ticket_code']} ({ticket.get('subject') or 'your issue'}) "
        f"has been marked as Resolved by {resolved_by}.\n\n"
        f"Please confirm if the issue is resolved, or reach out / raise a new ticket if the issue continues.\n"
    )
    return await anyio.to_thread.run_sync(
        send_email, ticket["sender_email"], subject, body
    )


if __name__ == "__main__":
    send_email(
        "damusrinu123456@gmail.com",
        "Test Gmail",
        "This is a test gmail sent from Python for demonstration purposes.",
    )