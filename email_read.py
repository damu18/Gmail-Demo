import email
import imaplib
import os
from email.policy import default
from dotenv import load_dotenv
from thefuzz import fuzz
import supabase
from followup_service import handle_if_sla_followup

load_dotenv()

FOLDER_MAP = {
    "inbox": "INBOX",
    "all": "[Gmail]/All Mail",
    "drafts": "[Gmail]/Drafts",
    "important": "[Gmail]/Important",
    "sent": "[Gmail]/Sent Mail",
    "spam": "[Gmail]/Spam",
    "starred": "[Gmail]/Starred",
    "trash": "[Gmail]/Trash",
}

def read_email_by_id(message_id: int, folder: str = "INBOX") -> dict[str, str]:
    email_address = os.environ["Gmail_USER"]
    email_password = os.environ["GMAIL_APP_PASSWORD"].replace(" ", "")

    mail = imaplib.IMAP4_SSL("imap.gmail.com", 993)

    try:
        mail.login(email_address, email_password)

        imap_folder = FOLDER_MAP.get(folder.lower(), folder)
        status, count = mail.select(f'"{imap_folder}"', readonly=True)
        if status != "OK":
            raise RuntimeError(f"Could not open folder: {imap_folder}")

        total = int(count[0])
        if message_id < 1 or message_id > total:
            raise LookupError(f"Email ID {message_id} not found in {folder} (total emails: {total}).")

        target_id = total - message_id + 1
        status, data = mail.fetch(str(target_id), "(RFC822)")
        if status != "OK" or not data or not isinstance(data[0], tuple):
            raise LookupError(f"Email not found in {folder}.")

        message = email.message_from_bytes(data[0][1], policy=default)
        body_part = message.get_body(preferencelist=("plain", "html"))
        raw_body = body_part.get_content() if body_part else ""
        cleaned_text = " ".join(raw_body.split())
        if fuzz.partial_ratio("<html", cleaned_text.lower()) >= 80 or fuzz.partial_ratio("<body", cleaned_text.lower()) >= 80:
            cleaned_text = " ".join(part.split(">", 1)[-1] if ">" in part else part for part in cleaned_text.split("<"))

        return {
            "message_id": str(message.get("Message-ID") or f"{folder.lower()}_{target_id}"),
            "from": str(message.get("From", "")),
            "to": str(message.get("To", "")),
            "date": str(message.get("Date", "")),
            "subject": str(message.get("Subject", "")),
            "body": " ".join(cleaned_text.split()),
            "folder": folder,
        }
    finally:
        mail.logout()