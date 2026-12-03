import os
from datetime import datetime, timezone
from dotenv import load_dotenv
from supabase import create_client, Client
from thefuzz import fuzz
from ticket_service import TicketCreate, build_ticket_record
from email_ack import send_ticket_acknowledgment
from followup_service import handle_if_sla_followup

load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_KEY")


def get_supabase_client() -> Client:
    if not SUPABASE_URL or not SUPABASE_KEY:
        raise ValueError("Missing SUPABASE_URL or SUPABASE_KEY in .env")
    return create_client(SUPABASE_URL, SUPABASE_KEY)


def get_next_ticket_sequence(supabase: Client) -> int:
    response = (
        supabase.table("tickets")
        .select("id")
        .order("id", desc=True)
        .limit(1)
        .execute()
    )
    if response.data and len(response.data) > 0:
        return int(response.data[0]["id"]) + 1
    return 1


def _is_past_due(due_at_val) -> bool:
    if not due_at_val:
        return False
    if isinstance(due_at_val, datetime):
        due_dt = due_at_val if due_at_val.tzinfo else due_at_val.replace(tzinfo=timezone.utc)
    else:
        due_dt = datetime.fromisoformat(str(due_at_val).replace("Z", "+00:00"))
        if due_dt.tzinfo is None:
            due_dt = due_dt.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) > due_dt


def _match_and_update_existing_ticket(
    supabase: Client,
    existing_tickets: list[dict],
    subject: str,
    body: str,
) -> dict | None:
    query_text = f"{subject} {body}".strip().lower()
    if not query_text or not existing_tickets:
        return None

    best_row = None
    best_score = 0

    for row in existing_tickets:
        code = (row.get("ticket_code") or "").strip()
        if not code:
            continue
        code_lower = code.lower()
        score = 100 if code_lower in query_text else fuzz.partial_ratio(code_lower, query_text)
        if score > best_score:
            best_score = score
            best_row = row

    if not best_row or best_score < 85:
        return None

    breached = bool(best_row.get("sla_breached")) or _is_past_due(best_row.get("due_at"))
    entry = f"[{subject}] {body}".strip()
    existing_note = (best_row.get("followup_note") or "").strip()
    updated_note = f"{existing_note}\n---\n{entry}" if existing_note else entry

    update_payload = {
        "sla_breached": breached,
        "followup_note": updated_note,
    }
    res = (
        supabase.table("tickets")
        .update(update_payload)
        .eq("id", best_row["id"])
        .execute()
    )
    if res.data:
        return res.data[0]
    return {**best_row, **update_payload}


def create_ticket_and_acknowledge(payload: TicketCreate) -> dict:
    supabase = get_supabase_client()
    seq_number = get_next_ticket_sequence(supabase)
    ticket_record = build_ticket_record(payload, seq_number)

    sender_email = ticket_record.get("sender_email") or getattr(payload, "sender_email", "")
    subject = ticket_record.get("subject") or getattr(payload, "subject", "")
    body = ticket_record.get("body") or getattr(payload, "body", "")

    existing_tickets = supabase.table("tickets").select("*").execute().data or []

    # 1. Check fuzzy match against existing ticket codes first so follow-ups update in-place
    updated_ticket = _match_and_update_existing_ticket(
        supabase,
        existing_tickets,
        subject,
        body,
    )
    if updated_ticket:
        return {
            "ticket": updated_ticket,
            "acknowledgment_sent": False,
            "sla_followup_updated": True,
        }

    # 2. Fallback to existing SLA follow-up service if needed
    breached_ticket = handle_if_sla_followup(
        supabase,
        existing_tickets,
        sender_email,
        subject,
        body,
    )
    if breached_ticket:
        return {
            "ticket": breached_ticket,
            "acknowledgment_sent": False,
            "sla_followup_updated": True,
        }

    # 3. Insert new ticket into Supabase `tickets` table
    insert_response = supabase.table("tickets").insert(ticket_record).execute()
    saved_ticket = insert_response.data[0] if insert_response.data else ticket_record

    # 4. Send automated acknowledgment email (sent email is not stored in Supabase)
    ack_sent = send_ticket_acknowledgment(
        recipient_email=saved_ticket["sender_email"],
        ticket_code=saved_ticket["ticket_code"],
        department=saved_ticket["department"],
        priority=saved_ticket["priority"],
        sla_duration=saved_ticket["sla_duration"],
        original_subject=saved_ticket.get("subject"),
    )

    return {
        "ticket": saved_ticket,
        "acknowledgment_sent": ack_sent,
    }