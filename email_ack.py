import os
import smtplib
from email.message import EmailMessage
from dotenv import load_dotenv

load_dotenv()

SMTP_SERVER = "smtp.gmail.com"
SMTP_PORT = 587
SENDER_EMAIL = os.getenv("GMAIL_USER")
SENDER_PASSWORD = os.getenv("GMAIL_APP_PASSWORD")

gmail_user = (os.getenv("GMAIL_USER") or "").strip().lower()
ALLOWED_TEST_RECIPIENTS = {
    email.strip().lower()
    for email in [
        gmail_user,
        "damu113518@gmail.com",
        "damusrinu123456@gmail.com",
    ]
    if email.strip()
}


def send_ticket_acknowledgment(
    recipient_email: str,
    ticket_code: str,
    department: str,
    priority: str,
    sla_duration: str,
    original_subject: str | None = None,
) -> bool:
    if not SENDER_EMAIL or not SENDER_PASSWORD:
        raise ValueError("Missing GMAIL_USER or GMAIL_APP_PASSWORD in .env")

    clean_recipient = (recipient_email or "").strip().lower()
    if clean_recipient not in ALLOWED_TEST_RECIPIENTS:
        print(
            f"Blocked outgoing email to {recipient_email}. Testing is restricted to {sorted(ALLOWED_TEST_RECIPIENTS)}."
        )
        return False

    subject_line = f"[{ticket_code}] Ticket Created - {department} ({priority} Priority)"
    if original_subject:
        subject_line = f"Re: {original_subject} [{ticket_code}]"

    body = f"""Hello,

Your support request has been received and a ticket has been created. Here are the details of your ticket:

- Ticket ID: {ticket_code}
- Assigned Department: {department}
- Priority Level: {priority}
- Expected Resolution Time (SLA): {sla_duration}

Our {department} team will review your request and get back to you within the SLA timeline mentioned above.

Best regards,
Support Team
"""

    msg = EmailMessage()
    msg["From"] = SENDER_EMAIL
    msg["To"] = recipient_email
    msg["Subject"] = subject_line
    msg.set_content(body)

    with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
        server.starttls()
        server.login(SENDER_EMAIL, SENDER_PASSWORD)
        server.send_message(msg)

    return True