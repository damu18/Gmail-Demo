import os
import asyncio
import imaplib
import email
from datetime import datetime, timezone
from email.utils import parseaddr
import anyio
from thefuzz import fuzz, process
from supabase import create_client, Client
from dotenv import load_dotenv
from ticket_service import TicketCreate
from supabase_tickets import create_ticket_and_acknowledge

load_dotenv()

supabase: Client = create_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_KEY"))

FOLDER_NAME = "inbox"

HR_KEYWORDS = ["payslip", "salary", "leave", "benefits", "vacation"]
IT_KEYWORDS = ["password", "laptop", "access", "wifi", "monitor"]
HIGH_PRIORITY_KEYWORDS = ["urgent", "broken", "immediate", "down", "crash"]
MEDIUM_PRIORITY_KEYWORDS = ["issue", "missing", "reset", "error", "delay", "help"]
TARGET_KEYWORDS = ["refund", "billing", "invoice", "database down", "outage"]


async def analyze_and_store_email_async(email_data: dict):
    subject = email_data.get("subject", "")
    content = f"{subject} {email_data.get('body', '')}"

    department = "General"
    priority = "Low"
    matched_keyword, match_type, match_score = None, None, 0

    best_hr = process.extractOne(subject, HR_KEYWORDS, scorer=fuzz.partial_ratio)
    best_it = process.extractOne(subject, IT_KEYWORDS, scorer=fuzz.partial_ratio)

    if best_hr and best_hr[1] > 80:
        department = "HR"
        matched_keyword, match_type, match_score = best_hr[0], "fuzzy", best_hr[1]
    elif best_it and best_it[1] > 80:
        department = "IT"
        matched_keyword, match_type, match_score = best_it[0], "fuzzy", best_it[1]

    best_pri = process.extractOne(subject, HIGH_PRIORITY_KEYWORDS, scorer=fuzz.partial_ratio)
    best_med = process.extractOne(subject, MEDIUM_PRIORITY_KEYWORDS, scorer=fuzz.partial_ratio)
    if best_pri and best_pri[1] > 80:
        priority = "High"
        if not matched_keyword:
            matched_keyword, match_type, match_score = best_pri[0], "fuzzy", best_pri[1]

    elif best_med and best_med[1] > 80:
        priority = "Medium"
        if not matched_keyword:
            matched_keyword, match_type, match_score = best_med[0], "fuzzy", best_med[1]

    if not matched_keyword:
        if best := process.extractOne(content, TARGET_KEYWORDS, scorer=fuzz.partial_ratio):
            if best[1] >= 85:
                matched_keyword, match_type, match_score = best[0], "fuzzy", best[1]

    if department == "General" and not matched_keyword and "ticket" not in content.lower():
        print(f"Skipping irrelevant email from {email_data.get('sender')} - No keywords matched.")
        return None

    record = {
        "message_id": email_data.get("message_id"),
        "sender": email_data.get("sender") or email_data.get("from"),
        "recipient": email_data.get("recipient") or email_data.get("to"),
        "subject": subject,
        "body": email_data.get("body"),
        "folder": email_data.get("folder", "Inbox"),
        "received_date": email_data.get("received_date") or datetime.now(timezone.utc).isoformat(),
        "matched_keyword": matched_keyword,
        "match_type": match_type,
        "match_score": match_score,
        "department": department,
        "priority": priority,
    }

    loop = asyncio.get_running_loop()
    res = await loop.run_in_executor(
        None,
        lambda: supabase.table("emails").upsert(record, on_conflict="message_id").execute(),
    )

    sender_name, sender_addr = parseaddr(record["sender"] or "")
    if sender_addr:
        ticket_payload = TicketCreate(
            sender_name=sender_name or None,
            sender_email=sender_addr,
            subject=subject,
            body=email_data.get("body") or "",
            department=department,
            priority=priority,
        )
        await anyio.to_thread.run_sync(create_ticket_and_acknowledge, ticket_payload)

    return res


async def fetch_and_process_unseen_emails(limit: int = 11):
    mail = imaplib.IMAP4_SSL("imap.gmail.com")
    mail.login(os.getenv("GMAIL_USER"), os.getenv("GMAIL_APP_PASSWORD"))
    mail.select(FOLDER_NAME)

    _, messages = mail.search(None, "UNSEEN")
    email_ids = messages[0].split()
    recent_email_ids = email_ids[-limit:]

    for e_id in recent_email_ids:
        _, msg_data = mail.fetch(e_id, "(RFC822)")
        msg = email.message_from_bytes(msg_data[0][1])

        body = ""
        if msg.is_multipart():
            for part in msg.walk():
                if part.get_content_type() == "text/plain":
                    body = part.get_payload(decode=True).decode(errors="ignore")
                    break
        else:
            body = msg.get_payload(decode=True).decode(errors="ignore")

        email_data = {
            "message_id": str(msg.get("Message-ID", e_id.decode())),
            "sender": str(msg.get("From", "")),
            "recipient": str(msg.get("To", "")),
            "subject": str(msg.get("Subject", "")),
            "body": body,
            "folder": FOLDER_NAME.capitalize(),
        }

        result = await analyze_and_store_email_async(email_data)
        if result:
            print(f"Stored UNSEEN mail from {email_data['sender']} -> {email_data['subject'][:25]}...")

    mail.logout()